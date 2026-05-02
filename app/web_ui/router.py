from __future__ import annotations

from collections import Counter, defaultdict
import logging
from datetime import date, datetime, timezone
from itertools import combinations
from typing import Any, Literal

import psycopg2
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, field_validator, model_validator
from psycopg2.pool import SimpleConnectionPool

from app.api.dependencies import get_db_pool, get_settings, website_required
from app.core.config import Settings
from app.core.exceptions import handle_db_error
from app.modules.games.encoder import STRICT_GAME_TYPE_ID, STRICT_TARGET_SCORE, encode_game_message
from app.modules.games.errors import InvalidMessageError
from app.modules.games.service import Service as GameService
from app.modules.logs.schemas import TelemetryBatchRequest, TelemetryEventRequest
from app.modules.logs.service import Service as LogService
from app.modules.players.errors import (
    AuthenticationError,
    NotFoundError as PlayerNotFoundError,
    ValidationError,
)
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.errors import NoSeasonError, NotFoundError as SeasonNotFoundError
from app.modules.seasons.service import Service as SeasonService
from app.web_ui.security import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_token,
    optional_web_user,
    require_web_user,
)


router = APIRouter(prefix="/web", tags=["web-ui"])
logger = logging.getLogger(__name__)


class WebLoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class WebCompetitiveRequest(BaseModel):
    is_competitive: bool


class WebPasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=6, max_length=128)


class BalanceRequest(BaseModel):
    player_ids: list[int] = Field(min_length=4, max_length=4)

    @field_validator("player_ids")
    @classmethod
    def require_four_unique_players(cls, value: list[int]) -> list[int]:
        if len(set(value)) != 4:
            raise ValueError("Choose four different players")
        return value


class LiveActionRequest(BaseModel):
    name: Literal[
        "goal",
        "gamelle",
        "lob_goal",
        "lob_gamelle",
        "gamelle_lob",
        "suicide_goal",
        "swap_players",
    ]
    side: Literal["red", "blue"]
    position: Literal["attack", "defense"] | None = None
    offset_time: int = Field(ge=0, le=4095)


class LiveGameRequest(BaseModel):
    red_attack_id: int
    red_defense_id: int
    blue_attack_id: int
    blue_defense_id: int
    game_type: Literal[0, 1]
    started_at: datetime | None = None
    duration_seconds: int = Field(ge=0, le=4095)
    actions: list[LiveActionRequest] = Field(min_length=1)

    @field_validator("blue_defense_id")
    @classmethod
    def require_unique_positions(cls, value: int, info) -> int:
        values = dict(info.data)
        player_ids = [
            values.get("red_attack_id"),
            values.get("red_defense_id"),
            values.get("blue_attack_id"),
            value,
        ]
        if len(set(player_ids)) != 4:
            raise ValueError("The four positions must contain four different players")
        return value


class StandardTeamRequest(BaseModel):
    attack: int
    defense: int


class StandardTeamsRequest(BaseModel):
    red: StandardTeamRequest
    blue: StandardTeamRequest


class StandardActionRequest(BaseModel):
    type: Literal[
        "goal",
        "gamelle",
        "lob_goal",
        "lob_gamelle",
        "gamelle_lob",
        "suicide_goal",
        "swap_players",
    ]
    side: Literal["red", "blue"]
    position: Literal["attack", "defense"] | None = None
    player_id: int | None = None
    offset_seconds: int = Field(ge=0, le=4095)

    @model_validator(mode="after")
    def require_position_for_scoring_actions(self) -> "StandardActionRequest":
        if self.type != "swap_players" and self.position is None:
            raise ValueError("Scoring actions require a position")
        return self


class StandardGameRequest(BaseModel):
    started_at: datetime | None = None
    game_type: Literal["free", "strict", 0, 1]
    duration_seconds: int = Field(ge=0, le=4095)
    teams: StandardTeamsRequest
    actions: list[StandardActionRequest] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_players(self) -> "StandardGameRequest":
        player_ids = [
            self.teams.red.attack,
            self.teams.red.defense,
            self.teams.blue.attack,
            self.teams.blue.defense,
        ]
        if len(set(player_ids)) != 4:
            raise ValueError("The four positions must contain four different players")
        return self


# ---------------------------------------------------------------------------
# Small serialization helpers


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        return datetime.now()

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _safe_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _game_type_key(value: Any) -> str:
    if isinstance(value, int):
        return "strict" if value == STRICT_GAME_TYPE_ID else "free"
    text = str(value or "").strip().lower()
    if text in {"1", "strict", "ranked"}:
        return "strict"
    return "free"


def _player_id(player: dict[str, Any]) -> int:
    return _as_int(player.get("id", player.get("player_id")))


def _serialize_player(player: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": _player_id(player),
        "username": str(player.get("username") or f"Player {_player_id(player)}"),
        "elo_score": _as_float(player.get("elo_score"), 1000.0) if player.get("elo_score") is not None else None,
        "is_competitive": bool(player.get("is_competitive", player.get("elo_score") is not None)),
        "is_admin": bool(player.get("is_admin")),
    }


def _public_game_row(game: dict[str, Any]) -> dict[str, Any]:
    red_score = _as_int(game.get("red_score"))
    blue_score = _as_int(game.get("blue_score"))
    return {
        "date": _safe_datetime(game.get("date")).isoformat(),
        "game_type": _game_type_key(game.get("game_type")),
        "red_score": red_score,
        "blue_score": blue_score,
        "winner": "red" if red_score > blue_score else "blue" if blue_score > red_score else "draw",
        "duration_seconds": _as_int(game.get("duration_seconds")),
    }


def _duration_bucket(seconds: int) -> str:
    if seconds < 180:
        return "under 3 min"
    if seconds < 360:
        return "3–6 min"
    if seconds < 600:
        return "6–10 min"
    return "10+ min"


def _score_bucket(red_score: int, blue_score: int) -> str:
    margin = abs(red_score - blue_score)
    if margin <= 1:
        return "nail-biters"
    if margin <= 3:
        return "controlled wins"
    return "blowouts"


NON_SCORING_ACTIONS = {"swap_players", "start", "end", "game_start", "game_end"}


def _all_players(game: dict[str, Any]) -> list[dict[str, Any]]:
    return list(game.get("red_team") or []) + list(game.get("blue_team") or [])


def _team_ids(game: dict[str, Any], side: str) -> tuple[int, ...]:
    team = game.get("red_team") if side == "red" else game.get("blue_team")
    return tuple(sorted(_player_id(player) for player in team or []))


def _winner_side(game: dict[str, Any]) -> str | None:
    red_score = _as_int(game.get("red_score"))
    blue_score = _as_int(game.get("blue_score"))
    if red_score == blue_score:
        return None
    return "red" if red_score > blue_score else "blue"


def _standard_game_type_id(value: str | int) -> int:
    if value in {STRICT_GAME_TYPE_ID, "strict"}:
        return STRICT_GAME_TYPE_ID
    return 0


def _standard_action_to_live_action(action: StandardActionRequest) -> dict[str, Any]:
    return {
        "name": action.type,
        "side": action.side,
        "position": None if action.type == "swap_players" else action.position,
        "offset_time": action.offset_seconds,
    }


def _standard_game_to_live_game(game: StandardGameRequest) -> LiveGameRequest:
    return LiveGameRequest(
        red_attack_id=game.teams.red.attack,
        red_defense_id=game.teams.red.defense,
        blue_attack_id=game.teams.blue.attack,
        blue_defense_id=game.teams.blue.defense,
        game_type=_standard_game_type_id(game.game_type),
        started_at=game.started_at,
        duration_seconds=game.duration_seconds,
        actions=[LiveActionRequest(**_standard_action_to_live_action(action)) for action in game.actions],
    )


def _scoring_event_count(game: dict[str, Any]) -> int:
    total = 0
    for player in _all_players(game):
        frequencies = player.get("action_frequencies") or {}
        for action_name, positions in frequencies.items():
            if action_name in NON_SCORING_ACTIONS or not isinstance(positions, dict):
                continue
            total += sum(_as_int(count) for count in positions.values())
    return total


def _anonymous_player_streaks(games: list[dict[str, Any]]) -> dict[str, int]:
    # Games arrive newest-first from the repository. Current streaks walk from
    # newest to oldest; longest streaks are calculated oldest to newest. Only
    # anonymous streak lengths are returned, never names.
    current: dict[int, dict[str, Any]] = {}
    stopped_current: set[int] = set()
    longest_win: dict[int, int] = defaultdict(int)
    longest_loss: dict[int, int] = defaultdict(int)
    running_win: dict[int, int] = defaultdict(int)
    running_loss: dict[int, int] = defaultdict(int)

    for game in games:
        winner = _winner_side(game)
        for side in ("red", "blue"):
            result = "W" if winner == side else "L" if winner else "D"
            for player in game.get(f"{side}_team") or []:
                pid = _player_id(player)
                if not pid or pid in stopped_current or result not in {"W", "L"}:
                    continue
                if pid not in current:
                    current[pid] = {"result": result, "count": 1}
                elif current[pid]["result"] == result:
                    current[pid]["count"] += 1
                else:
                    stopped_current.add(pid)

    for game in reversed(games):
        winner = _winner_side(game)
        for side in ("red", "blue"):
            result = "W" if winner == side else "L" if winner else "D"
            for player in game.get(f"{side}_team") or []:
                pid = _player_id(player)
                if not pid:
                    continue
                if result == "W":
                    running_win[pid] += 1
                    running_loss[pid] = 0
                elif result == "L":
                    running_loss[pid] += 1
                    running_win[pid] = 0
                else:
                    running_win[pid] = 0
                    running_loss[pid] = 0
                longest_win[pid] = max(longest_win[pid], running_win[pid])
                longest_loss[pid] = max(longest_loss[pid], running_loss[pid])

    current_win = max((row["count"] for row in current.values() if row["result"] == "W"), default=0)
    current_loss = max((row["count"] for row in current.values() if row["result"] == "L"), default=0)
    return {
        "current_win": int(current_win),
        "current_loss": int(current_loss),
        "longest_win": int(max(longest_win.values(), default=0)),
        "longest_loss": int(max(longest_loss.values(), default=0)),
    }


def _build_public_stats(games: list[dict[str, Any]], player_count: int = 0) -> dict[str, Any]:
    total_games = len(games)
    durations = [_as_int(game.get("duration_seconds")) for game in games if _as_int(game.get("duration_seconds")) > 0]
    total_points = sum(_as_int(game.get("red_score")) + _as_int(game.get("blue_score")) for game in games)
    scoring_events = sum(_scoring_event_count(game) for game in games)
    strict_games = [game for game in games if _game_type_key(game.get("game_type")) == "strict"]

    winner_counts = Counter(_winner_side(game) or "draw" for game in games)
    duration_buckets = Counter(_duration_bucket(_as_int(game.get("duration_seconds"))) for game in games)
    score_buckets = Counter(_score_bucket(_as_int(game.get("red_score")), _as_int(game.get("blue_score"))) for game in games)
    game_times = [_safe_datetime(game.get("date")) for game in games]
    half_hourly = Counter((game_time.hour * 2) + (game_time.minute // 30) for game_time in game_times)

    fastest = min(durations) if durations else None
    longest = max(durations) if durations else None
    avg_duration = (sum(durations) / len(durations)) if durations else None
    points_per_minute = total_points / (sum(durations) / 60) if durations and sum(durations) > 0 else None

    margins = [abs(_as_int(game.get("red_score")) - _as_int(game.get("blue_score"))) for game in games]
    biggest_margin = max(margins) if margins else None
    closest_share = (sum(1 for margin in margins if margin <= 1) / total_games) if total_games else None

    best_hour = None
    if half_hourly:
        slot, count = half_hourly.most_common(1)[0]
        best_hour = {"hour": slot // 2, "minute": (slot % 2) * 30, "games": count}

    streaks = _anonymous_player_streaks(games)

    return {
        "metrics": {
            "games_tracked": total_games,
            "player_count": player_count,
            "strict_share": len(strict_games) / total_games if total_games else None,
            "average_duration_seconds": avg_duration,
            "fastest_game_seconds": fastest,
            "longest_game_seconds": longest,
            "total_points": total_points,
            "goals_tracked": scoring_events or total_points,
            "points_per_minute": points_per_minute,
            "closest_game_share": closest_share,
            "biggest_margin": biggest_margin,
            "red_win_rate": winner_counts["red"] / total_games if total_games else None,
            "blue_win_rate": winner_counts["blue"] / total_games if total_games else None,
        },
        "charts": {
            "winner_split": dict(winner_counts),
            "duration_buckets": dict(duration_buckets),
            "score_buckets": dict(score_buckets),
            "hourly_distribution": [
                {"slot": slot, "hour": slot // 2, "minute": (slot % 2) * 30, "games": half_hourly[slot]}
                for slot in range(48)
            ],
        },
        "facts": [
            {"label": "Rush hour", "value": f"{best_hour['hour']:02d}:{best_hour['minute']:02d}" if best_hour else "—", "detail": f"{best_hour['games']} games started around then" if best_hour else "Not enough matches yet."},
            {"label": "Chaos index", "value": f"{round((points_per_minute or 0) * 10) / 10} pts/min", "detail": "Average scoring pace this season."},
            {"label": "Drama rate", "value": f"{round((closest_share or 0) * 100)}%", "detail": "Matches decided by one point or less."},
            {"label": "Hot hand", "value": f"W{streaks['current_win']}" if streaks['current_win'] else "—", "detail": "Longest current winning streak."},
            {"label": "Cold spell", "value": f"L{streaks['current_loss']}" if streaks['current_loss'] else "—", "detail": "Longest current losing streak."},
            {"label": "Season heater", "value": f"W{streaks['longest_win']}" if streaks['longest_win'] else "—", "detail": "Best win streak in this season."},
            {"label": "Rough patch", "value": f"L{streaks['longest_loss']}" if streaks['longest_loss'] else "—", "detail": "Longest losing run in this season."},
            {"label": "Table bias check", "value": f"Red {round((winner_counts['red'] / total_games) * 100)}%" if total_games else "—", "detail": "How often red wins this season."},
        ],
        "recent_games": [_public_game_row(game) for game in games[:8]],
    }


def _build_player_contributions(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats: dict[int, dict[str, Any]] = {}
    recent_order: list[int] = []

    for game in reversed(games):
        winner = _winner_side(game)
        red_score = _as_int(game.get("red_score"))
        blue_score = _as_int(game.get("blue_score"))
        for side in ("red", "blue"):
            team = game.get(f"{side}_team") or []
            own_score = red_score if side == "red" else blue_score
            opp_score = blue_score if side == "red" else red_score
            for player in team:
                pid = _player_id(player)
                if pid not in stats:
                    stats[pid] = {
                        "player_id": pid,
                        "username": player.get("username"),
                        "games": 0,
                        "wins": 0,
                        "point_swing": 0,
                        "attack_values": [],
                        "recent_results": [],
                    }
                    recent_order.append(pid)
                stats[pid]["games"] += 1
                stats[pid]["wins"] += int(winner == side)
                stats[pid]["point_swing"] += own_score - opp_score
                if player.get("time_in_attack") is not None:
                    stats[pid]["attack_values"].append(_as_float(player.get("time_in_attack")))
                stats[pid]["recent_results"].append("W" if winner == side else "L")

    result = []
    for item in stats.values():
        streak = 0
        current = item["recent_results"][-1] if item["recent_results"] else None
        if current:
            for mark in reversed(item["recent_results"]):
                if mark != current:
                    break
                streak += 1
        result.append(
            {
                "player_id": item["player_id"],
                "username": item["username"],
                "games": item["games"],
                "wins": item["wins"],
                "win_rate": item["wins"] / item["games"] if item["games"] else None,
                "point_swing": item["point_swing"],
                "attack_share": sum(item["attack_values"]) / len(item["attack_values"]) if item["attack_values"] else None,
                "current_streak": f"{current}{streak}" if current else "—",
            }
        )
    return sorted(result, key=lambda row: (row["wins"], row["point_swing"], row["games"]), reverse=True)


def _build_duo_chemistry(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    duo_stats: dict[tuple[int, int], dict[str, Any]] = {}
    for game in games:
        winner = _winner_side(game)
        for side in ("red", "blue"):
            team = game.get(f"{side}_team") or []
            if len(team) != 2:
                continue
            key = tuple(sorted(_player_id(player) for player in team))
            names = { _player_id(player): player.get("username") for player in team }
            if key not in duo_stats:
                duo_stats[key] = {"player_ids": list(key), "players": names, "games": 0, "wins": 0}
            duo_stats[key]["games"] += 1
            duo_stats[key]["wins"] += int(winner == side)

    result = []
    for key, row in duo_stats.items():
        result.append(
            {
                "player_ids": list(key),
                "players": [{"id": pid, "username": row["players"].get(pid)} for pid in key],
                "games": row["games"],
                "wins": row["wins"],
                "win_rate": row["wins"] / row["games"] if row["games"] else None,
            }
        )
    return sorted(result, key=lambda row: (row["games"], row["win_rate"] or 0), reverse=True)


def _build_opponent_network(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    opponent_stats: dict[tuple[int, int], dict[str, Any]] = {}
    for game in games:
        red_team = game.get("red_team") or []
        blue_team = game.get("blue_team") or []
        if not red_team or not blue_team:
            continue
        winner = _winner_side(game)
        for red_player in red_team:
            for blue_player in blue_team:
                red_id = _player_id(red_player)
                blue_id = _player_id(blue_player)
                if red_id == blue_id:
                    continue
                key = tuple(sorted((red_id, blue_id)))
                if key not in opponent_stats:
                    opponent_stats[key] = {
                        "player_ids": list(key),
                        "players": {},
                        "games": 0,
                        "wins_by_player": {str(key[0]): 0, str(key[1]): 0},
                    }
                row = opponent_stats[key]
                row["players"][red_id] = red_player.get("username")
                row["players"][blue_id] = blue_player.get("username")
                row["games"] += 1
                if winner == "red":
                    row["wins_by_player"][str(red_id)] = row["wins_by_player"].get(str(red_id), 0) + 1
                elif winner == "blue":
                    row["wins_by_player"][str(blue_id)] = row["wins_by_player"].get(str(blue_id), 0) + 1

    result = []
    for key, row in opponent_stats.items():
        result.append(
            {
                "player_ids": list(key),
                "players": [{"id": pid, "username": row["players"].get(pid)} for pid in key],
                "games": row["games"],
                "wins_by_player": row["wins_by_player"],
            }
        )
    return sorted(result, key=lambda row: row["games"], reverse=True)


def _build_registration_leaderboard(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats: dict[int, dict[str, Any]] = {}
    for game in games:
        registered_by = game.get("registered_by") or {}
        player_id = _player_id(registered_by)
        if not player_id:
            continue
        if player_id not in stats:
            stats[player_id] = {
                "id": player_id,
                "player_id": player_id,
                "username": registered_by.get("username") or f"Player {player_id}",
                "is_competitive": bool(registered_by.get("is_competitive")),
                "games_registered": 0,
            }
        stats[player_id]["games_registered"] += 1

    return sorted(stats.values(), key=lambda row: (-row["games_registered"], row["username"].lower()))


def _build_private_dashboard(
    *,
    players: list[dict[str, Any]],
    competitive_players: list[dict[str, Any]],
    games: list[dict[str, Any]],
) -> dict[str, Any]:
    serialized_players = [_serialize_player(player) for player in players]
    competitive = [_serialize_player(player) for player in competitive_players]
    partnerships = _build_duo_chemistry(games)
    opponents = _build_opponent_network(games)
    return {
        "players": serialized_players,
        "competitive_players": competitive,
        "games": games,
        "leaderboard": competitive,
        "registration_leaderboard": _build_registration_leaderboard(games),
        "contributions": _build_player_contributions(games),
        "partnership_network": partnerships,
        "opponent_network": opponents,
        "duos": partnerships,
    }


def _user_payload(user: dict[str, Any] | None, *, current_elo: float | None = None) -> dict[str, Any] | None:
    if user is None:
        return None
    is_competitive = bool(user.get("is_competitive"))
    payload = {
        "id": int(user["id"]),
        "username": str(user["username"]),
        "is_competitive": is_competitive,
        "is_admin": bool(user.get("is_admin")),
    }
    if is_competitive and current_elo is not None:
        payload["current_elo"] = round(float(current_elo), 1)
    return payload


def _current_elo_for_user(
    db_pool: SimpleConnectionPool,
    user: dict[str, Any] | None,
    season_id: int | None = None,
) -> float | None:
    if user is None or not bool(user.get("is_competitive")):
        return None
    player_service = PlayerService(db_pool)
    try:
        elo = player_service.get_player_current_elo(int(user["id"]), season_id=season_id)
        return elo if elo is not None else 1000.0
    except Exception:
        try:
            player_service.repository.rollback()
        except Exception:
            pass
        logger.exception("Failed to load current ELO for user %s", user.get("id"))
        return None
    finally:
        player_service.close()


def _session_payload(
    *,
    db_pool: SimpleConnectionPool,
    user: dict[str, Any] | None,
    season_id: int | None = None,
) -> dict[str, Any]:
    return {
        "authenticated": user is not None,
        "user": _user_payload(user, current_elo=_current_elo_for_user(db_pool, user, season_id)),
    }


def _set_session_cookie(
    *,
    response: Response,
    request: Request,
    settings: Settings,
    user: dict[str, Any],
) -> None:
    token = create_session_token(user, settings.app_client_secret_key)
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=(
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"
        ),
    )


def _best_effort_server_event(
    *,
    db_pool: SimpleConnectionPool,
    request: Request,
    settings: Settings,
    user: dict[str, Any] | None,
    name: str,
    properties: dict[str, Any] | None = None,
) -> None:
    """Record server-observed access without making analytics a hard dependency.

    Client-side product telemetry is useful for UX flows, but private data access
    should also be observed from the endpoint that actually served the data.
    """

    log_service = LogService(db_pool)
    try:
        log_service.log_telemetry_batch(
            TelemetryBatchRequest(
                events=[
                    TelemetryEventRequest(
                        name=name,
                        route=request.url.path,
                        properties=properties or {},
                    )
                ]
            ),
            user=user,
            request=request,
            settings=settings,
        )
    except Exception:
        try:
            log_service.repository.rollback()
        except Exception:
            pass
        logger.exception("Failed to record server telemetry event %s", name)
    finally:
        log_service.close()


# ---------------------------------------------------------------------------
# Service loading helpers


def _load_bootstrap(db_pool: SimpleConnectionPool, season_id: int | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    season_service = SeasonService(db_pool)
    player_service = PlayerService(db_pool)
    game_service = GameService(db_pool)
    try:
        seasons = season_service.list_seasons()
        players = player_service.get_players()
        games = game_service.get_all_games_summary(season_id=season_id)
        return seasons, players, games
    finally:
        season_service.close()
        player_service.close()
        game_service.close()


def _load_private_dashboard(db_pool: SimpleConnectionPool, season_id: int | None) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    game_service = GameService(db_pool)
    try:
        players = player_service.get_players()
        competitive_players = player_service.get_players_elo(season_id=season_id)
        games = game_service.get_all_games_summary(season_id=season_id)
        return _build_private_dashboard(players=players, competitive_players=competitive_players, games=games)
    finally:
        player_service.close()
        game_service.close()


def _load_seasons_and_players(db_pool: SimpleConnectionPool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    season_service = SeasonService(db_pool)
    player_service = PlayerService(db_pool)
    try:
        return season_service.list_seasons(), player_service.get_players()
    finally:
        season_service.close()
        player_service.close()


def _create_encoded_live_game(
    *,
    game: LiveGameRequest,
    game_service: GameService,
    include_encoded_message: bool = False,
    registered_by_player_id: int | None = None,
) -> dict[str, Any]:
    actions = [action.model_dump() for action in game.actions]
    started_at = _safe_datetime(game.started_at or datetime.now())
    duration_seconds = game.duration_seconds
    if game.game_type == STRICT_GAME_TYPE_ID:
        duration_seconds = min(
            duration_seconds,
            max((_as_int(action.get("offset_time")) for action in actions), default=duration_seconds),
        )
    message = encode_game_message(
        start_time=started_at,
        red_attack_id=game.red_attack_id,
        red_defense_id=game.red_defense_id,
        blue_attack_id=game.blue_attack_id,
        blue_defense_id=game.blue_defense_id,
        game_type=game.game_type,
        actions=actions,
        duration_seconds=duration_seconds,
    )
    game_id = game_service.add_game(message, registered_by_player_id=registered_by_player_id)
    payload: dict[str, Any] = {"game_id": game_id}
    if include_encoded_message:
        payload["encoded_message"] = message
    return payload


def _current_season_game_counts(db_pool: SimpleConnectionPool) -> dict[int, int]:
    game_service = GameService(db_pool)
    try:
        games = game_service.get_all_games_summary(season_id=None)
    finally:
        game_service.close()

    counts: Counter[int] = Counter()
    for game in games:
        for player in _all_players(game):
            player_id = _player_id(player)
            if player_id:
                counts[player_id] += 1
    return dict(counts)


def _serialize_players_for_setup(
    players: list[dict[str, Any]],
    game_counts: dict[int, int],
) -> list[dict[str, Any]]:
    serialized = []
    for player in players:
        row = _serialize_player(player)
        row["games_played"] = int(game_counts.get(row["id"], 0))
        serialized.append(row)
    return sorted(serialized, key=lambda row: (-row["games_played"], row["username"].lower(), row["id"]))


# ---------------------------------------------------------------------------
# Team balancing


def _elo_for_player(player: dict[str, Any]) -> float:
    if player.get("elo_score") is None:
        return 1000.0
    return _as_float(player.get("elo_score"), 1000.0)


def _best_balanced_split(players: list[dict[str, Any]]) -> dict[str, Any]:
    by_id = {_player_id(player): player for player in players}
    player_ids = sorted(by_id)
    alternatives: list[dict[str, Any]] = []

    seen: set[tuple[int, int]] = set()
    for combo in combinations(player_ids, 2):
        red_ids = tuple(sorted(combo))
        blue_ids = tuple(sorted(set(player_ids) - set(red_ids)))
        canonical = min(red_ids, blue_ids)
        if canonical in seen:
            continue
        seen.add(canonical)
        red_strength = sum(_elo_for_player(by_id[player_id]) for player_id in red_ids)
        blue_strength = sum(_elo_for_player(by_id[player_id]) for player_id in blue_ids)
        diff = abs(red_strength - blue_strength)
        alternatives.append(
            {
                "red_ids": list(red_ids),
                "blue_ids": list(blue_ids),
                "red_strength": round(red_strength, 1),
                "blue_strength": round(blue_strength, 1),
                "difference": round(diff, 1),
            }
        )

    alternatives.sort(key=lambda item: (item["difference"], item["red_ids"]))
    best = alternatives[0]

    def team_payload(ids: list[int]) -> list[dict[str, Any]]:
        team = [_serialize_player(by_id[player_id]) for player_id in ids]
        team.sort(key=lambda player: player.get("elo_score") or 1000, reverse=True)
        return [
            {**team[0], "recommended_position": "attack"},
            {**team[1], "recommended_position": "defense"},
        ]

    return {
        "red_team": team_payload(best["red_ids"]),
        "blue_team": team_payload(best["blue_ids"]),
        "red_strength": best["red_strength"],
        "blue_strength": best["blue_strength"],
        "difference": best["difference"],
        "alternatives": alternatives[:3],
        "explanation": (
            "Teams are ranked by the smallest difference in combined competitive rating. "
            "Players without a rating are treated as 1000, then the stronger player on each side is suggested for attack."
        ),
    }


# ---------------------------------------------------------------------------
# Routes


@router.get("/me")
def me(
    user: dict[str, Any] | None = Depends(optional_web_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    return _session_payload(db_pool=db_pool, user=user)


@router.post("/login")
def login(
    login_data: WebLoginRequest,
    response: Response,
    request: Request,
    _: None = Depends(website_required),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    try:
        user = player_service.login(login_data.username, login_data.password)
        _set_session_cookie(response=response, request=request, settings=settings, user=user)
        _best_effort_server_event(
            db_pool=db_pool,
            request=request,
            settings=settings,
            user=user,
            name="audit.login_success",
        )
        return {
            "authenticated": True,
            "user": _user_payload(user, current_elo=_current_elo_for_user(db_pool, user)),
        }
    except (PlayerNotFoundError, AuthenticationError):
        _best_effort_server_event(
            db_pool=db_pool,
            request=request,
            settings=settings,
            user=None,
            name="audit.login_failure",
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.post("/logout")
def logout(response: Response) -> dict[str, Any]:
    response.delete_cookie(SESSION_COOKIE_NAME, samesite="lax")
    return {"authenticated": False, "user": None}


@router.post("/events", status_code=status.HTTP_202_ACCEPTED)
def record_product_events(
    batch: TelemetryBatchRequest,
    request: Request,
    _: None = Depends(website_required),
    user: dict[str, Any] | None = Depends(optional_web_user),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, int]:
    """Accept batched first-party product telemetry from the bundled website.

    Events are structured and validated so the UI can track intent-level actions
    without leaking passwords, names, tokens, or arbitrary DOM text. The player
    id is derived from the signed HttpOnly session cookie when available.
    """

    log_service = LogService(db_pool)
    try:
        accepted = log_service.log_telemetry_batch(
            batch,
            user=user,
            request=request,
            settings=settings,
        )
        return {"accepted": accepted}
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        log_service.close()


@router.put("/account/competitive")
def update_my_competitive_status(
    data: WebCompetitiveRequest,
    response: Response,
    request: Request,
    user: dict[str, Any] = Depends(require_web_user),
    _: None = Depends(website_required),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    try:
        player_service.update_competitive_status(
            player_id=int(user["id"]),
            is_competitive=data.is_competitive,
        )
        updated_user = {
            "id": int(user["id"]),
            "username": str(user["username"]),
            "is_competitive": data.is_competitive,
            "is_admin": bool(user.get("is_admin")),
        }
        _set_session_cookie(response=response, request=request, settings=settings, user=updated_user)
        return {
            "message": "Competitive status updated successfully",
            "me": {
                "authenticated": True,
                "user": _user_payload(updated_user, current_elo=_current_elo_for_user(db_pool, updated_user)),
            },
        }
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.put("/account/password")
def update_my_password(
    data: WebPasswordRequest,
    user: dict[str, Any] = Depends(require_web_user),
    _: None = Depends(website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, str]:
    player_service = PlayerService(db_pool)
    try:
        player_service.update_password(
            player_id=int(user["id"]),
            current_password=data.current_password,
            new_password=data.new_password,
        )
        return {"message": "Password updated successfully"}
    except AuthenticationError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.get("/home")
def home_bootstrap(
    season_id: int | None = Query(None),
    _: None = Depends(website_required),
    user: dict[str, Any] | None = Depends(optional_web_user),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        # Public homepage stats are intentionally current-season only. Do not honor
        # a query-string season override here because the homepage should stay a
        # simple anonymous pulse of the active table.
        seasons, players, games = _load_bootstrap(db_pool, None)
        return {
            "me": _session_payload(db_pool=db_pool, user=user, season_id=None),
            "seasons": [
                {
                    "id": _as_int(season.get("id")),
                    "start_date": _safe_date(season.get("start_date")),
                    "end_date": _safe_date(season.get("end_date")),
                }
                for season in seasons
            ],
            "public_stats": _build_public_stats(games, player_count=len(players)),
            "contact_email": getattr(settings, "contact_email", "hicham.dahmou@isc.cnrs.fr"),
        }
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/record/bootstrap")
def record_bootstrap(
    season_id: int | None = Query(None),
    _: None = Depends(website_required),
    user: dict[str, Any] | None = Depends(optional_web_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        seasons, players = _load_seasons_and_players(db_pool)
        if user is None:
            return {
                "me": _session_payload(db_pool=db_pool, user=user),
                "seasons": [
                    {
                        "id": _as_int(season.get("id")),
                        "start_date": _safe_date(season.get("start_date")),
                        "end_date": _safe_date(season.get("end_date")),
                    }
                    for season in seasons
                ],
                "players": [],
            }
        game_counts = _current_season_game_counts(db_pool)
        return {
            "me": _session_payload(db_pool=db_pool, user=user),
            "seasons": [
                {
                    "id": _as_int(season.get("id")),
                    "start_date": _safe_date(season.get("start_date")),
                    "end_date": _safe_date(season.get("end_date")),
                }
                for season in seasons
            ],
            "players": _serialize_players_for_setup(players, game_counts),
        }
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/private/dashboard")
def private_dashboard(
    request: Request,
    season_id: int | None = Query(None),
    user: dict[str, Any] = Depends(require_web_user),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        dashboard = _load_private_dashboard(db_pool, season_id)
        _best_effort_server_event(
            db_pool=db_pool,
            request=request,
            settings=settings,
            user=user,
            name="audit.private_dashboard_access",
            properties={"season_id": season_id or "current"},
        )
        return dashboard
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/private/games/{game_id}/detail")
def private_game_detail(
    game_id: int,
    request: Request,
    user: dict[str, Any] = Depends(require_web_user),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    game_service = GameService(db_pool)
    try:
        summary = game_service.get_game_summary(game_id=game_id)
        timeline = game_service.get_game_timeline(game_id=game_id)
        if summary is None or timeline is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
        _best_effort_server_event(
            db_pool=db_pool,
            request=request,
            settings=settings,
            user=user,
            name="audit.game_detail_access",
            properties={"game_id": game_id},
        )
        return {"summary": summary, "timeline": timeline}
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        game_service.close()


@router.get("/private/players/{player_id}/profile")
def player_profile(
    player_id: int,
    request: Request,
    season_id: int | None = Query(None),
    user: dict[str, Any] = Depends(require_web_user),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    try:
        profile = player_service.get_player_profile(player_id, season_id=season_id)
        if int(player_id) != int(user["id"]) and not bool(profile.get("player", {}).get("is_competitive")):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only competitive profiles and your own profile are available")
        _best_effort_server_event(
            db_pool=db_pool,
            request=request,
            settings=settings,
            user=user,
            name="audit.player_profile_access",
            properties={
                "player_id": player_id,
                "profile_player_id": player_id,
                "season_id": season_id or "current",
            },
        )
        return profile
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.post("/balance")
def balance_teams(
    request_data: BalanceRequest,
    _: None = Depends(website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    try:
        competitive_players = {_player_id(player): _serialize_player(player) for player in player_service.get_players_elo()}
        active_players = {_player_id(player): _serialize_player(player) for player in player_service.get_players()}
        selected = []
        missing = []
        for player_id in request_data.player_ids:
            player = competitive_players.get(player_id) or active_players.get(player_id)
            if player is None:
                missing.append(player_id)
                continue
            if player.get("elo_score") is None:
                player["elo_score"] = competitive_players.get(player_id, {}).get("elo_score", 1000.0)
            selected.append(player)
        if missing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown players: {missing}")
        return _best_balanced_split(selected)
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.post("/games/standard", status_code=status.HTTP_201_CREATED)
def add_standard_game(
    game: StandardGameRequest,
    _: None = Depends(website_required),
    user: dict[str, Any] | None = Depends(optional_web_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    game_service = GameService(db_pool)
    try:
        return _create_encoded_live_game(
            game=_standard_game_to_live_game(game),
            game_service=game_service,
            include_encoded_message=True,
            registered_by_player_id=int(user["id"]) if user else None,
        )
    except InvalidMessageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        game_service.close()
