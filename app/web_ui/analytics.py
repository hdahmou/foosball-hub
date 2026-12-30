"""Pure, database-free analytics helpers for Foosball Hub web endpoints."""

from __future__ import annotations

from collections import Counter
from datetime import UTC
from itertools import chain
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.modules.games.action_catalog import ActionCatalog
from app.modules.games.elo import DEFAULT_ELO
from app.modules.games.encoder import STRICT_GAME_TYPE_ID
from app.modules.games.role_metrics import combine_role_usages
from app.web_ui.presenters import as_float, as_int, player_id, safe_datetime, serialize_player


QUARTER_HOUR_SLOTS = 96


def game_type_key(value: Any) -> str:
    if isinstance(value, int):
        return "strict" if value == STRICT_GAME_TYPE_ID else "free"
    text = str(value or "").strip().lower()
    if text in {"1", "strict", "ranked"}:
        return "strict"
    return "free"


def game_result(game: dict[str, Any]) -> tuple[int, int, str]:
    red_score = as_int(game.get("red_score"))
    blue_score = as_int(game.get("blue_score"))
    if red_score > blue_score:
        winner = "red"
    elif blue_score > red_score:
        winner = "blue"
    else:
        winner = "draw"
    return red_score, blue_score, winner


def build_score_progression(
    actions: list[dict[str, Any]],
    action_catalog: ActionCatalog | None,
) -> list[dict[str, int]]:
    """Build ordered score-change steps for a game's 'Who was ahead' sparkline."""
    if not actions or action_catalog is None:
        return []

    red_score = 0
    blue_score = 0
    progression: list[dict[str, int]] = []
    for action in actions:
        action_name = str(action.get("action_type") or action.get("name") or "")
        if action_name == "swap_players":
            continue
        side = str(action.get("side") or "")
        red_delta, blue_delta = action_catalog.score_delta({"name": action_name, "side": side})
        if not red_delta and not blue_delta:
            continue
        red_score += red_delta
        blue_score += blue_delta
        progression.append({
            "time": as_int(action.get("offset_time", action.get("time"))),
            "blue_score": blue_score,
            "red_score": red_score,
        })
    return progression


def compute_biggest_deficit(
    progression: list[dict[str, int]],
    winner: str,
) -> dict[str, int] | None:
    """Return the largest score deficit overcome by the eventual winner, if any."""
    if winner not in {"red", "blue"} or not progression:
        return None

    worst: dict[str, int] | None = None
    for step in progression:
        winner_score = step["red_score"] if winner == "red" else step["blue_score"]
        loser_score = step["blue_score"] if winner == "red" else step["red_score"]
        deficit = loser_score - winner_score
        if deficit > 0 and (worst is None or deficit > worst["deficit"]):
            worst = {
                "deficit": deficit,
                "winner_score": winner_score,
                "loser_score": loser_score,
            }
    return worst


def build_anonymized_replay(
    game_info: dict[str, Any],
    actions: list[dict[str, Any]],
    action_catalog: ActionCatalog | None,
) -> dict[str, Any]:
    """Build an anonymized goal-by-goal replay of one game (no player names or IDs)."""
    red_score = 0
    blue_score = 0
    events: list[dict[str, Any]] = []

    for action in actions:
        action_type = str(action.get("action_type") or action.get("name") or "")
        side = str(action.get("side") or "")
        if action_type != "swap_players" and action_catalog is not None:
            red_delta, blue_delta = action_catalog.score_delta({"name": action_type, "side": side})
            red_score += red_delta
            blue_score += blue_delta
        events.append({
            "time": as_int(action.get("offset_time", action.get("time"))),
            "side": side,
            "position": None if action_type == "swap_players" else action.get("position"),
            "action_type": action_type,
            "red_score": red_score,
            "blue_score": blue_score,
        })

    return {
        "date": safe_datetime(game_info.get("start_time")).isoformat(),
        "game_type": game_type_key(game_info.get("game_type")),
        "duration_seconds": as_int(game_info.get("duration")),
        "red_score": as_int(game_info.get("red_final_score")),
        "blue_score": as_int(game_info.get("blue_final_score")),
        "events": events,
    }


def viewer_time_zone(name: str | None) -> ZoneInfo:
    """Return the viewer's IANA time zone, or UTC when the name is missing or unknown."""
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return ZoneInfo("UTC")


def build_time_of_day_distribution(
    games: list[dict[str, Any]],
    time_zone: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Bucket games into 96 quarter-hour slots (00:00..23:45, viewer's time) and identify the busiest slot."""
    if not games:
        return [], None

    zone = viewer_time_zone(time_zone)
    quarter_hourly: Counter[int] = Counter()
    for game in games:
        game_time = safe_datetime(game.get("date")).replace(tzinfo=UTC).astimezone(zone)
        slot = game_time.hour * 4 + game_time.minute // 15
        quarter_hourly[slot] += 1

    def _slot_dict(slot_index: int) -> dict[str, Any]:
        hour = slot_index // 4
        minute = (slot_index % 4) * 15
        return {
            "slot": slot_index,
            "hour": hour,
            "minute": minute,
            "label": f"{hour:02d}:{minute:02d}",
            "games": quarter_hourly[slot_index],
        }

    distribution = [_slot_dict(slot) for slot in range(QUARTER_HOUR_SLOTS)]
    busiest_slot_index = min(
        quarter_hourly,
        key=lambda slot: (-quarter_hourly[slot], slot),
    )
    return distribution, _slot_dict(busiest_slot_index)


def build_public_stats(
    games: list[dict[str, Any]],
    *,
    player_count: int | None = None,
    latest_game_replay: dict[str, Any] | None = None,
    time_zone: str | None = None,
) -> dict[str, Any]:
    total_games = len(games)
    total_duration = 0
    total_goals = 0
    recent_games: list[dict[str, Any]] = []
    season_player_ids: set[int] = set()

    for game in games:
        red_score, blue_score, winner = game_result(game)
        game_type = game_type_key(game.get("game_type"))
        game_time = safe_datetime(game.get("date"))
        duration = as_int(game.get("duration_seconds"))

        for participant in chain(game.get("red_team") or [], game.get("blue_team") or []):
            pid = player_id(participant)
            if pid:
                season_player_ids.add(pid)
            # All six kinds of goal; switches are not part of these counts.
            for by_position in (participant.get("action_frequencies") or {}).values():
                total_goals += sum(by_position.values())

        total_duration += max(duration, 0)

        if len(recent_games) < 6:
            recent_games.append({
                "date": game_time.isoformat(),
                "game_type": game_type,
                "red_score": red_score,
                "blue_score": blue_score,
                "winner": winner,
                "duration_seconds": duration,
            })

    time_of_day, busiest_slot = build_time_of_day_distribution(games, time_zone)
    active_season_players = len(season_player_ids) if player_count is None else player_count

    return {
        "metrics": {
            "games_tracked": total_games,
            "player_count": active_season_players,
            "total_duration_seconds": total_duration,
            "total_goals": total_goals,
        },
        "charts": {
            "time_of_day": time_of_day,
            "busiest_slot": busiest_slot,
        },
        "recent_games": recent_games,
        "last_game_replay": latest_game_replay,
    }


def _format_streak(mark: str | None, count: int) -> str:
    return f"{mark}{count}" if mark and count else "—"


def build_player_contributions(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats: dict[int, dict[str, Any]] = {}

    for game in reversed(games):
        red_score, blue_score, winner = game_result(game)
        margin = red_score - blue_score
        for side, swing in (("red", margin), ("blue", -margin)):
            won = winner == side
            mark = "W" if won else "L"
            for player in game.get(f"{side}_team") or []:
                pid = player_id(player)
                if pid not in stats:
                    stats[pid] = {
                        "player_id": pid,
                        "username": player.get("username"),
                        "games": 0,
                        "wins": 0,
                        "point_swing": 0,
                        "role_usages": [],
                        "last_result": None,
                        "streak": 0,
                    }
                row = stats[pid]
                row["games"] += 1
                row["wins"] += int(won)
                row["point_swing"] += swing
                role_usage = player.get("role_usage")
                if role_usage is not None:
                    row["role_usages"].append(role_usage)
                if row["last_result"] != mark:
                    row["last_result"] = mark
                    row["streak"] = 0
                row["streak"] += 1

    result = []
    for row in stats.values():
        result.append({
            "player_id": row["player_id"],
            "username": row["username"],
            "games": row["games"],
            "wins": row["wins"],
            "win_rate": row["wins"] / row["games"],
            "point_swing": row["point_swing"],
            "role_usage": combine_role_usages(row["role_usages"]),
            "current_streak": _format_streak(row["last_result"], row["streak"]),
        })
    return sorted(result, key=lambda row: (row["wins"], row["point_swing"], row["games"]), reverse=True)


def build_duo_chemistry(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    duo_stats: dict[tuple[int, int], dict[str, Any]] = {}
    for game in reversed(games):
        _, _, winner = game_result(game)
        for side in ("red", "blue"):
            team = game.get(f"{side}_team") or []
            if len(team) != 2:
                continue
            first, second = team
            first_id = player_id(first)
            second_id = player_id(second)
            key = tuple(sorted((first_id, second_id)))
            if key not in duo_stats:
                names = {
                    first_id: first.get("username"),
                    second_id: second.get("username"),
                }
                duo_stats[key] = {
                    "player_ids": list(key),
                    "players": [{"id": pid, "username": names[pid]} for pid in key],
                    "games": 0,
                    "wins": 0,
                    "losses": 0,
                    "results": [],
                }
            row = duo_stats[key]
            row["games"] += 1
            if winner == side:
                row["wins"] += 1
                row["results"].append("W")
            elif winner != "draw":
                row["losses"] += 1
                row["results"].append("L")

    result = []
    for row in duo_stats.values():
        result.append({
            "player_ids": row["player_ids"],
            "players": row["players"],
            "games": row["games"],
            "wins": row["wins"],
            "losses": row["losses"],
            "win_rate": row["wins"] / row["games"],
            "last_10_results": row["results"][-10:],
        })
    return sorted(result, key=lambda row: (row["games"], row["win_rate"]), reverse=True)


def build_opponent_network(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    opponent_stats: dict[tuple[int, int], dict[str, Any]] = {}
    for game in reversed(games):
        red_team = game.get("red_team") or []
        blue_team = game.get("blue_team") or []
        _, _, winner = game_result(game)
        for red_player in red_team:
            red_id = player_id(red_player)
            for blue_player in blue_team:
                blue_id = player_id(blue_player)
                if red_id == blue_id:
                    continue
                key = tuple(sorted((red_id, blue_id)))
                if key not in opponent_stats:
                    opponent_stats[key] = {
                        "players": {},
                        "games": 0,
                        "wins_by_player": {str(pid): 0 for pid in key},
                        "results": [],
                    }
                row = opponent_stats[key]
                row["players"][red_id] = red_player.get("username")
                row["players"][blue_id] = blue_player.get("username")
                row["games"] += 1
                if winner == "red":
                    row["wins_by_player"][str(red_id)] += 1
                    row["results"].append("W" if key[0] == red_id else "L")
                elif winner == "blue":
                    row["wins_by_player"][str(blue_id)] += 1
                    row["results"].append("W" if key[0] == blue_id else "L")

    result = []
    for key, row in opponent_stats.items():
        result.append({
            "player_ids": list(key),
            "players": [{"id": pid, "username": row["players"][pid]} for pid in key],
            "games": row["games"],
            "wins_by_player": row["wins_by_player"],
            "perspective_player_id": key[0],
            "last_10_results": row["results"][-10:],
        })
    return sorted(result, key=lambda row: row["games"], reverse=True)


def build_registration_leaderboard(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats: dict[int, dict[str, Any]] = {}
    for game in games:
        registered_by = game.get("registered_by") or {}
        pid = player_id(registered_by)
        if not pid:
            continue
        if pid not in stats:
            stats[pid] = {
                "id": pid,
                "player_id": pid,
                "username": registered_by.get("username") or f"Player {pid}",
                "is_competitive": bool(registered_by.get("is_competitive")),
                "games_registered": 0,
            }
        stats[pid]["games_registered"] += 1

    return sorted(stats.values(), key=lambda row: (-row["games_registered"], row["username"].lower()))


def build_private_dashboard(
    *,
    players: list[dict[str, Any]],
    competitive_players: list[dict[str, Any]],
    games: list[dict[str, Any]],
) -> dict[str, Any]:
    competitive = [serialize_player(player) for player in competitive_players]
    partnerships = build_duo_chemistry(games)
    return {
        "players": [serialize_player(player) for player in players],
        "competitive_players": competitive,
        "games": games,
        "leaderboard": competitive,
        "registration_leaderboard": build_registration_leaderboard(games),
        "contributions": build_player_contributions(games),
        "partnership_network": partnerships,
        "opponent_network": build_opponent_network(games),
        "duos": partnerships,
    }


def best_balanced_split(players: list[dict[str, Any]]) -> dict[str, Any]:
    by_id = {player_id(player): player for player in players}
    ratings = {pid: as_float(player.get("elo_score"), DEFAULT_ELO) for pid, player in by_id.items()}
    alternatives = []

    # Fix one player on red to enumerate each split exactly once.
    first, *others = sorted(by_id)
    for teammate in others:
        red_ids = [first, teammate]
        blue_ids = [pid for pid in others if pid != teammate]
        red_strength = sum(ratings[pid] for pid in red_ids)
        blue_strength = sum(ratings[pid] for pid in blue_ids)
        alternatives.append({
            "red_ids": red_ids,
            "blue_ids": blue_ids,
            "red_strength": round(red_strength, 1),
            "blue_strength": round(blue_strength, 1),
            "difference": round(abs(red_strength - blue_strength), 1),
        })

    alternatives.sort(key=lambda item: (item["difference"], item["red_ids"]))
    best = alternatives[0]

    def team_payload(ids: list[int]) -> list[dict[str, Any]]:
        team = [serialize_player(by_id[pid]) for pid in ids]
        team.sort(key=lambda player: ratings[player["id"]], reverse=True)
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
        "alternatives": alternatives,
        "explanation": (
            "Teams are ranked by the smallest difference in combined competitive rating. "
            f"Casual players count as {DEFAULT_ELO}. The stronger player on each side is suggested for attack."
        ),
    }
