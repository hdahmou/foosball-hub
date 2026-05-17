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
MIN_COMPLETED_SCORE = 10
STRICT_TARGET_SCORE = MIN_COMPLETED_SCORE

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

WIRE_ONLY_ACTIONS = {"start_game", "end_game"}


def mapped_action_names() -> frozenset[str]:
    return frozenset(
        str(action_type["name"])
        for action_type in _ID_ACTION_TYPE_MAP.values()
        if action_type["name"] not in WIRE_ONLY_ACTIONS
    )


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


def validate_compact_actions(actions: list[dict[str, Any]]) -> None:
    if not actions:
        raise InvalidMessageError("Game message does not contain any actions")

    previous_offset = -1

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

        get_action_type_id(action)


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

    validate_compact_actions(actions)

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
