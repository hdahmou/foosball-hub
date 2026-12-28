from __future__ import annotations

from collections import Counter
from itertools import chain
from typing import Any

from app.modules.games.elo import DEFAULT_ELO
from app.modules.games.encoder import STRICT_GAME_TYPE_ID
from app.modules.games.role_metrics import combine_role_usages
from app.web_ui.presenters import as_float, as_int, player_id, safe_datetime, serialize_player


NON_SCORING_ACTIONS = {"swap_players", "start", "end", "game_start", "game_end"}


def _game_type_key(value: Any) -> str:
    if isinstance(value, int):
        return "strict" if value == STRICT_GAME_TYPE_ID else "free"
    text = str(value or "").strip().lower()
    if text in {"1", "strict", "ranked"}:
        return "strict"
    return "free"


def _game_result(game: dict[str, Any]) -> tuple[int, int, str]:
    red_score = as_int(game.get("red_score"))
    blue_score = as_int(game.get("blue_score"))
    if red_score > blue_score:
        winner = "red"
    elif blue_score > red_score:
        winner = "blue"
    else:
        winner = "draw"
    return red_score, blue_score, winner


def _duration_bucket(seconds: int) -> str:
    if seconds < 180:
        return "under 3 min"
    if seconds < 360:
        return "3–6 min"
    if seconds < 600:
        return "6–10 min"
    return "10+ min"


def _score_bucket(margin: int) -> str:
    if margin <= 1:
        return "nail-biters"
    if margin <= 3:
        return "controlled wins"
    return "blowouts"


def _scoring_event_count(game: dict[str, Any]) -> int:
    total = 0
    for player in chain(game.get("red_team") or [], game.get("blue_team") or []):
        frequencies = player.get("action_frequencies") or {}
        for action_name, positions in frequencies.items():
            if action_name in NON_SCORING_ACTIONS or not isinstance(positions, dict):
                continue
            total += sum(as_int(count) for count in positions.values())
    return total


def _anonymous_player_streaks(games: list[dict[str, Any]]) -> dict[str, int]:
    current: dict[int, tuple[str, int]] = {}
    running: dict[int, tuple[str, int]] = {}
    longest = {"W": 0, "L": 0}

    # The repository returns games newest first. Walk them chronologically.
    for game in reversed(games):
        _, _, winner = _game_result(game)
        for side in ("red", "blue"):
            if winner == side:
                result = "W"
            elif winner == "draw":
                result = "D"
            else:
                result = "L"

            for player in game.get(f"{side}_team") or []:
                pid = player_id(player)
                if not pid:
                    continue
                if result == "D":
                    # Draws break season records but are ignored for current form.
                    running.pop(pid, None)
                    continue
                for streaks in (current, running):
                    previous, count = streaks.get(pid, ("", 0))
                    streaks[pid] = (result, count + 1 if previous == result else 1)
                longest[result] = max(longest[result], running[pid][1])

    return {
        "current_win": max((count for mark, count in current.values() if mark == "W"), default=0),
        "current_loss": max((count for mark, count in current.values() if mark == "L"), default=0),
        "longest_win": longest["W"],
        "longest_loss": longest["L"],
    }


def _fact(label: str, value: str, detail: str) -> dict[str, str]:
    return {"label": label, "value": value, "detail": detail}


def _format_streak(mark: str, count: int) -> str:
    return f"{mark}{count}" if count else "—"


def build_public_stats(games: list[dict[str, Any]], player_count: int = 0) -> dict[str, Any]:
    total_games = len(games)
    total_points = 0
    scoring_events = 0
    strict_games = 0
    durations = []
    biggest_margin = None
    winner_counts = Counter()
    duration_buckets = Counter()
    score_buckets = Counter()
    half_hourly = Counter()
    recent_games = []

    for game in games:
        red_score, blue_score, winner = _game_result(game)
        game_type = _game_type_key(game.get("game_type"))
        game_time = safe_datetime(game.get("date"))
        duration = as_int(game.get("duration_seconds"))
        margin = abs(red_score - blue_score)

        total_points += red_score + blue_score
        scoring_events += _scoring_event_count(game)
        if game_type == "strict":
            strict_games += 1
        if duration > 0:
            durations.append(duration)
        if biggest_margin is None or margin > biggest_margin:
            biggest_margin = margin

        winner_counts[winner] += 1
        duration_buckets[_duration_bucket(duration)] += 1
        score_buckets[_score_bucket(margin)] += 1
        half_hourly[game_time.hour * 2 + game_time.minute // 30] += 1

        if len(recent_games) < 8:
            recent_games.append({
                "date": game_time.isoformat(),
                "game_type": game_type,
                "red_score": red_score,
                "blue_score": blue_score,
                "winner": winner,
                "duration_seconds": duration,
            })

    total_duration = sum(durations)
    avg_duration = total_duration / len(durations) if durations else None
    points_per_minute = total_points / (total_duration / 60) if total_duration else None
    closest_share = score_buckets["nail-biters"] / total_games if total_games else None
    red_win_rate = winner_counts["red"] / total_games if total_games else None

    hourly_distribution = []
    peak_time = "—"
    peak_detail = "Not enough matches yet."
    if half_hourly:
        peak_slot, peak_count = half_hourly.most_common(1)[0]
        peak_time = f"{peak_slot // 2:02d}:{(peak_slot % 2) * 30:02d}"
        peak_detail = f"{peak_count} games started around then"
        hourly_distribution = [
            {
                "slot": slot,
                "hour": slot // 2,
                "minute": (slot % 2) * 30,
                "games": half_hourly[slot],
            }
            for slot in range(48)
        ]

    streaks = _anonymous_player_streaks(games)
    pace = round((points_per_minute or 0) * 10) / 10
    drama_rate = round((closest_share or 0) * 100)
    hot_hand = _format_streak("W", streaks["current_win"])
    cold_spell = _format_streak("L", streaks["current_loss"])
    season_heater = _format_streak("W", streaks["longest_win"])
    rough_patch = _format_streak("L", streaks["longest_loss"])
    table_bias = f"Red {round(red_win_rate * 100)}%" if red_win_rate is not None else "—"

    return {
        "metrics": {
            "games_tracked": total_games,
            "player_count": player_count,
            "strict_share": strict_games / total_games if total_games else None,
            "average_duration_seconds": avg_duration,
            "fastest_game_seconds": min(durations, default=None),
            "longest_game_seconds": max(durations, default=None),
            "total_points": total_points,
            "goals_tracked": scoring_events or total_points,
            "points_per_minute": points_per_minute,
            "closest_game_share": closest_share,
            "biggest_margin": biggest_margin,
            "red_win_rate": red_win_rate,
            "blue_win_rate": winner_counts["blue"] / total_games if total_games else None,
        },
        "charts": {
            "winner_split": dict(winner_counts),
            "duration_buckets": dict(duration_buckets),
            "score_buckets": dict(score_buckets),
            "hourly_distribution": hourly_distribution,
        },
        "facts": [
            _fact("Peak slot", peak_time, peak_detail),
            _fact("Chaos index", f"{pace} pts/min", "Average scoring pace this season."),
            _fact("Drama rate", f"{drama_rate}%", "Matches decided by one point or less."),
            _fact("Hot hand", hot_hand, "Longest current winning streak."),
            _fact("Cold spell", cold_spell, "Longest current losing streak."),
            _fact("Season heater", season_heater, "Best win streak in this season."),
            _fact("Rough patch", rough_patch, "Longest losing run in this season."),
            _fact("Table bias check", table_bias, "How often red wins this season."),
        ],
        "recent_games": recent_games,
    }


def build_player_contributions(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats: dict[int, dict[str, Any]] = {}

    for game in reversed(games):
        red_score, blue_score, winner = _game_result(game)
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
    for game in games:
        _, _, winner = _game_result(game)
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
                }
            row = duo_stats[key]
            row["games"] += 1
            row["wins"] += int(winner == side)

    for row in duo_stats.values():
        row["win_rate"] = row["wins"] / row["games"]
    return sorted(duo_stats.values(), key=lambda row: (row["games"], row["win_rate"]), reverse=True)


def build_opponent_network(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    opponent_stats: dict[tuple[int, int], dict[str, Any]] = {}
    for game in games:
        red_team = game.get("red_team") or []
        blue_team = game.get("blue_team") or []
        _, _, winner = _game_result(game)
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
                    }
                row = opponent_stats[key]
                row["players"][red_id] = red_player.get("username")
                row["players"][blue_id] = blue_player.get("username")
                row["games"] += 1
                if winner == "red":
                    row["wins_by_player"][str(red_id)] += 1
                elif winner == "blue":
                    row["wins_by_player"][str(blue_id)] += 1

    result = []
    for key, row in opponent_stats.items():
        result.append({
            "player_ids": list(key),
            "players": [{"id": pid, "username": row["players"][pid]} for pid in key],
            "games": row["games"],
            "wins_by_player": row["wins_by_player"],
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
