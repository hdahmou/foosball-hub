from __future__ import annotations

from typing import Any

MIN_ROLE_GAMES = 5  # as many as it takes to have a best partner


def _safe_float(value: Any, fallback: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return number if number >= 0 else fallback


def _normalize_position(value: Any) -> str:
    return "defense" if value == "defense" else "attack"


def _opposite_position(position: str) -> str:
    return "defense" if position == "attack" else "attack"


def _usage_from_seconds(attack_seconds: float, defense_seconds: float) -> dict[str, float]:
    total_seconds = attack_seconds + defense_seconds
    if total_seconds <= 0:
        return {
            "attack_share": 0.5,
            "defense_share": 0.5,
            "attack_seconds": 0.0,
            "defense_seconds": 0.0,
        }

    return {
        "attack_share": attack_seconds / total_seconds,
        "defense_share": defense_seconds / total_seconds,
        "attack_seconds": attack_seconds,
        "defense_seconds": defense_seconds,
    }


def build_role_usage_by_player_game(
    *,
    players: list[dict[str, Any]],
    actions: list[dict[str, Any]],
    duration_seconds: Any,
) -> dict[int, dict[str, float]]:
    """Calculate elapsed attack/defense time for each player_game row."""
    side_by_player_game_id: dict[int, str] = {}
    current_positions: dict[int, str] = {}
    seconds_by_game_id: dict[int, dict[str, float]] = {}

    for player in players:
        player_game_id = int(player["player_game_id"])
        position = _normalize_position(player.get("initial_position"))
        side_by_player_game_id[player_game_id] = str(player.get("side") or "")
        current_positions[player_game_id] = position
        seconds_by_game_id[player_game_id] = {"attack": 0.0, "defense": 0.0}

    duration = _safe_float(duration_seconds)
    if duration <= 0:
        return {
            player_game_id: _usage_from_seconds(0.0, 0.0)
            for player_game_id in side_by_player_game_id
        }

    last_time = 0.0
    sorted_actions = sorted(
        actions,
        key=lambda action: (
            _safe_float(action.get("offset_time", action.get("time"))),
            int(action.get("action_id") or 0),
        ),
    )

    for action in sorted_actions:
        action_type = action.get("action_type", action.get("name"))
        if action_type != "swap_players":
            continue

        action_time = min(duration, _safe_float(action.get("offset_time", action.get("time"))))
        elapsed = max(0.0, action_time - last_time)
        if elapsed:
            for player_game_id, position in current_positions.items():
                seconds_by_game_id[player_game_id][position] += elapsed
        last_time = max(last_time, action_time)

        action_side = str(action.get("side") or "")
        for player_game_id, player_side in side_by_player_game_id.items():
            if player_side == action_side:
                current_positions[player_game_id] = _opposite_position(
                    current_positions[player_game_id]
                )

    final_elapsed = max(0.0, duration - last_time)
    if final_elapsed:
        for player_game_id, position in current_positions.items():
            seconds_by_game_id[player_game_id][position] += final_elapsed

    return {
        player_game_id: _usage_from_seconds(seconds["attack"], seconds["defense"])
        for player_game_id, seconds in seconds_by_game_id.items()
    }


def build_single_player_role_usage(
    *,
    side: Any,
    initial_position: Any,
    swap_actions: list[dict[str, Any]],
    duration_seconds: Any,
) -> dict[str, float]:
    usage_by_player_game = build_role_usage_by_player_game(
        players=[
            {
                "player_game_id": 0,
                "side": side,
                "initial_position": initial_position,
            }
        ],
        actions=swap_actions,
        duration_seconds=duration_seconds,
    )
    return usage_by_player_game[0]


def build_role_performance(games: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Win rate per role, where each game counts by the share of it spent in that role.

    A win with 55% defense is 0.55 of a win in defense and 0.45 in attack, so every game still
    counts once. Below MIN_ROLE_GAMES in a role it is too early to give a win rate.
    """
    result = []
    for role in ("attack", "defense"):
        shares = [(game["role_usage"][f"{role}_share"], game["result"] == "win") for game in games]
        played = sum(share for share, _ in shares)
        won = sum(share for share, is_win in shares if is_win)
        count = round(played, 6)  # parts of games can add up to 4.9999999999
        result.append(
            {
                "role": role,
                "games": count,
                "win_rate": won / played if count >= MIN_ROLE_GAMES else None,
            }
        )
    return result


def combine_role_usages(usages: list[dict[str, Any]]) -> dict[str, float] | None:
    if not usages:
        return None

    attack_seconds = sum(_safe_float(usage.get("attack_seconds")) for usage in usages)
    defense_seconds = sum(_safe_float(usage.get("defense_seconds")) for usage in usages)
    return _usage_from_seconds(attack_seconds, defense_seconds)
