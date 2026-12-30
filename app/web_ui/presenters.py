from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, date, datetime
from itertools import chain
from typing import Any

from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.modules.games.elo import DEFAULT_ELO, LEAGUE_MIN_ELO
from app.modules.players.service import COMPETITIVE_COOLDOWN, Service as PlayerService
from app.modules.seasons.errors import NoSeasonError
from app.modules.seasons.repository import utc_today


logger = logging.getLogger(__name__)


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        parsed = datetime.now(UTC)

    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def safe_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def player_id(player: dict[str, Any]) -> int:
    return as_int(player.get("id", player.get("player_id")))


def serialize_player(player: dict[str, Any]) -> dict[str, Any]:
    identifier = player_id(player)
    elo = player.get("elo_score")
    return {
        "id": identifier,
        "username": str(player.get("username") or f"Player {identifier}"),
        "elo_score": as_float(elo, DEFAULT_ELO) if elo is not None else None,
        "is_competitive": bool(player.get("is_competitive", elo is not None)),
        "is_admin": bool(player.get("is_admin")),
    }


def serialize_admin_player(player: dict[str, Any]) -> dict[str, Any]:
    last_game_at = player.get("last_game_at")
    played_current = bool(player.get("played_current_season"))
    if played_current:
        activity_group = "current_season"
    elif last_game_at is not None:
        activity_group = "past_seasons"
    else:
        activity_group = "never_played"

    return {
        **serialize_player(player),
        "last_game_at": safe_datetime(last_game_at).isoformat() if last_game_at is not None else None,
        "activity_group": activity_group,
    }


def serialize_season(season: dict[str, Any]) -> dict[str, Any]:
    today = utc_today()
    if season["start_date"] > today:
        status = "scheduled"
    elif season["end_date"] is not None and season["end_date"] < today:
        status = "closed"
    else:
        status = "current"
    return {
        "id": as_int(season.get("id")),
        "start_date": safe_date(season.get("start_date")),
        "end_date": safe_date(season.get("end_date")),
        "status": status,
    }


def serialize_admin_season(season: dict[str, Any]) -> dict[str, Any]:
    return {
        **serialize_season(season),
        "games_count": as_int(season.get("games_count")),
        "players_count": as_int(season.get("players_count")),
    }


def serialize_players_for_setup(
    players: list[dict[str, Any]],
    games: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    counts: Counter[int] = Counter()
    for game in games:
        for player in chain(game.get("red_team") or [], game.get("blue_team") or []):
            identifier = player_id(player)
            if identifier:
                counts[identifier] += 1

    rows = [serialize_player(player) for player in players]
    for row in rows:
        row["games_played"] = counts[row["id"]]
    return sorted(rows, key=lambda row: (-row["games_played"], row["username"].lower(), row["id"]))


def user_payload(user: dict[str, Any] | None, *, current_elo: float | None = None) -> dict[str, Any] | None:
    if user is None:
        return None
    is_competitive = bool(user.get("is_competitive"))
    payload: dict[str, Any] = {
        "id": int(user["id"]),
        "username": str(user["username"]),
        "is_competitive": is_competitive,
        "is_admin": bool(user.get("is_admin")),
    }
    if is_competitive and current_elo is not None:
        payload["current_elo"] = current_elo
    return payload


def current_elo_for_user(
    db_pool: ThreadedConnectionPool | None,
    user: dict[str, Any] | None,
    season_id: int | None = None,
    *,
    conn: connection | None = None,
) -> float | None:
    if user is None or not user.get("is_competitive"):
        return None

    with PlayerService(db_pool, conn=conn) as players:
        try:
            return players.get_player_current_elo(int(user["id"]), season_id=season_id)
        except NoSeasonError:
            return None
        except Exception:
            logger.exception("Failed to load current ELO for user %s", user.get("id"))
            try:
                players.repository.rollback()
            except Exception:
                logger.exception("Failed to roll back ELO lookup")
            return None


def rank_summary_for_user(
    db_pool: ThreadedConnectionPool | None,
    user: dict[str, Any] | None,
    season_id: int | None = None,
    *,
    conn: connection | None = None,
) -> dict[str, int | None]:
    if user is None or not user.get("is_competitive"):
        return {"rank": None, "ranked_player_count": 0}

    with PlayerService(db_pool, conn=conn) as players:
        try:
            return players.get_player_rank_summary(int(user["id"]), season_id=season_id)
        except NoSeasonError:
            return {"rank": None, "ranked_player_count": 0}
        except Exception:
            logger.exception("Failed to load rank summary for user %s", user.get("id"))
            try:
                players.repository.rollback()
            except Exception:
                logger.exception("Failed to roll back rank lookup")
            return {"rank": None, "ranked_player_count": 0}


def competitive_by_name(
    user: dict[str, Any] | None,
    db_pool: ThreadedConnectionPool | None = None,
    conn: connection | None = None,
) -> dict[str, bool]:
    """Who is competitive and who isn't. Only competitive players get to see it."""
    if user is None or not user.get("is_competitive"):
        return {}
    with PlayerService(db_pool, conn=conn) as players:
        return {player["username"]: bool(player["is_competitive"]) for player in players.get_players()}


def session_payload(
    *,
    user: dict[str, Any] | None,
    db_pool: ThreadedConnectionPool | None = None,
    conn: connection | None = None,
    season_id: int | None = None,
) -> dict[str, Any]:
    elo = current_elo_for_user(db_pool, user, season_id, conn=conn)
    return {
        "authenticated": user is not None,
        "user": user_payload(user, current_elo=elo),
        "league_min_elo": LEAGUE_MIN_ELO,
        "competitive": competitive_by_name(user, db_pool, conn),
    }


def account_payload(
    conn: connection,
    user: dict[str, Any],
    competitive_available_at: datetime | None,
) -> dict[str, Any]:
    payload = session_payload(conn=conn, user=user)
    rank_summary = rank_summary_for_user(None, user, conn=conn)
    payload["user"].update(
        rank=rank_summary["rank"],
        ranked_player_count=rank_summary["ranked_player_count"],
        competitive_available_at=competitive_available_at,
        competitive_cooldown_days=COMPETITIVE_COOLDOWN.days,
    )
    return payload
