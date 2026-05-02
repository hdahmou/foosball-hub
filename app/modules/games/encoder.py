from __future__ import annotations

import json
import string
from datetime import datetime
from pathlib import Path
from typing import Any

from app.modules.games.errors import InvalidMessageError


BASE64_CHARS = string.ascii_uppercase + string.ascii_lowercase + string.digits + "-_"
MAX_TWO_DIGIT_VALUE = 64**2 - 1
STRICT_GAME_TYPE_ID = 1
STRICT_TARGET_SCORE = 10

_ID_ACTION_TYPE_MAP = json.loads(
    Path(__file__).with_name("id_action_type_map.json").read_text(encoding="utf-8-sig")
)
_ACTION_TYPE_ID_LOOKUP = {
    (
        action_type["name"],
        action_type.get("side") or "",
        action_type.get("position") or "",
    ): int(action_id)
    for action_id, action_type in _ID_ACTION_TYPE_MAP.items()
}

ACTION_IMPACTS: dict[str, tuple[int, int]] = {
    "goal": (1, 0),
    "gamelle": (0, -1),
    "lob_goal": (2, 0),
    "lob_gamelle": (2, -1),
    "gamelle_lob": (-1, 2),
    "suicide_goal": (0, 1),
    "swap_players": (0, 0),
}

SCORING_ACTIONS = {name for name, (actor, other) in ACTION_IMPACTS.items() if actor or other}


def encode_number(value: int, width: int) -> str:
    if not isinstance(value, int) or value < 0:
        raise InvalidMessageError(f"Cannot encode invalid value: {value}")
    if value >= 64**width:
        raise InvalidMessageError(
            f"Value {value} is too large for a {width}-character compact field"
        )

    chars = ["A"] * width
    remaining = value
    for index in range(width - 1, -1, -1):
        chars[index] = BASE64_CHARS[remaining % 64]
        remaining //= 64
    return "".join(chars)


def encode_action(offset_time: int, action_type_id: int) -> str:
    return f"{encode_number(int(offset_time), 2)}{encode_number(int(action_type_id), 1)}"


def get_action_type_id(action: dict[str, Any]) -> int:
    name = str(action.get("name") or "")
    side = str(action.get("side") or "")
    position = "" if name == "swap_players" else str(action.get("position") or "")
    action_type_id = _ACTION_TYPE_ID_LOOKUP.get((name, side, position))
    if action_type_id is None:
        raise InvalidMessageError(f"Unknown action mapping: {name}/{side}/{position}")
    return action_type_id


def action_score_delta(action: dict[str, Any]) -> tuple[int, int]:
    name = str(action.get("name") or "")
    side = str(action.get("side") or "")
    actor_impact, other_impact = ACTION_IMPACTS.get(name, (0, 0))
    if side == "red":
        return actor_impact, other_impact
    if side == "blue":
        return other_impact, actor_impact
    return 0, 0


def validate_live_actions(
    *,
    game_type: int,
    actions: list[dict[str, Any]],
    enforce_strict_completion: bool = True,
) -> None:
    if not actions:
        raise InvalidMessageError("Game message does not contain any actions")

    if not any(action.get("name") in SCORING_ACTIONS for action in actions):
        raise InvalidMessageError("A game must contain at least one scoring action")

    previous_offset = -1
    red_score = 0
    blue_score = 0
    strict_target_reached = False

    for action in actions:
        try:
            offset_time = int(action.get("offset_time", action.get("time")))
        except (TypeError, ValueError):
            raise InvalidMessageError("Every action needs a valid offset time")

        if offset_time < 0 or offset_time > MAX_TWO_DIGIT_VALUE:
            raise InvalidMessageError("Action time is outside the supported compact range")
        if offset_time < previous_offset:
            raise InvalidMessageError("Actions must be ordered by increasing time")
        previous_offset = offset_time

        name = str(action.get("name") or "")
        if name not in ACTION_IMPACTS:
            raise InvalidMessageError(f"Unknown action type: {name}")

        if strict_target_reached:
            raise InvalidMessageError("Strict games stop immediately when a side reaches at least 10")

        red_delta, blue_delta = action_score_delta(action)
        next_red_score = red_score + red_delta
        next_blue_score = blue_score + blue_delta

        if game_type == STRICT_GAME_TYPE_ID:
            strict_target_reached = (
                next_red_score >= STRICT_TARGET_SCORE or next_blue_score >= STRICT_TARGET_SCORE
            )

        red_score = next_red_score
        blue_score = next_blue_score

    if game_type == STRICT_GAME_TYPE_ID and enforce_strict_completion and not strict_target_reached:
        raise InvalidMessageError("Strict games must reach at least 10 before saving")


def encode_game_message(
    *,
    start_time: datetime,
    red_attack_id: int,
    red_defense_id: int,
    blue_attack_id: int,
    blue_defense_id: int,
    game_type: int,
    actions: list[dict[str, Any]],
    duration_seconds: int,
) -> str:
    player_ids = [red_attack_id, red_defense_id, blue_attack_id, blue_defense_id]
    if len(set(player_ids)) != 4:
        raise InvalidMessageError("The four game positions must contain four different players")

    for player_id in player_ids:
        if player_id < 0 or player_id > MAX_TWO_DIGIT_VALUE:
            raise InvalidMessageError(
                f"Player id {player_id} is outside the compact payload range"
            )

    if duration_seconds < 0 or duration_seconds > MAX_TWO_DIGIT_VALUE:
        raise InvalidMessageError("Game duration is outside the supported compact range")

    validate_live_actions(game_type=game_type, actions=actions)

    metadata = "".join(
        [
            encode_number(start_time.year, 2),
            encode_number(start_time.month, 1),
            encode_number(start_time.day, 1),
            encode_number(start_time.hour, 1),
            encode_number(start_time.minute, 1),
            encode_number(start_time.second, 1),
            *(encode_number(player_id, 2) for player_id in player_ids),
            encode_number(game_type, 1),
        ]
    )

    encoded_actions = [encode_action(0, _ACTION_TYPE_ID_LOOKUP[("start_game", "", "")])]
    for action in actions:
        encoded_actions.append(
            encode_action(int(action.get("offset_time", action.get("time"))), get_action_type_id(action))
        )
    encoded_actions.append(
        encode_action(int(duration_seconds), _ACTION_TYPE_ID_LOOKUP[("end_game", "", "")])
    )

    return f"{metadata}{''.join(encoded_actions)}"
