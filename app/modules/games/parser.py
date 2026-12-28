from __future__ import annotations

import json
import string
from datetime import UTC, datetime
from pathlib import Path


BASE64_CHARS = string.ascii_uppercase + string.ascii_lowercase + string.digits + "-_"
GAME_METADATA_LENGTH = [
    ("year", 2),
    ("month", 1),
    ("day", 1),
    ("hour", 1),
    ("minute", 1),
    ("seconds", 1),
    ("id1", 2),
    ("id2", 2),
    ("id3", 2),
    ("id4", 2),
    ("game_type", 1),
]
ID_ACTION_TYPE_MAP = json.loads(
    Path(__file__).with_name("id_action_type_map.json").read_text(encoding="utf-8-sig")
)


def base64_value(value: str) -> int:
    return sum(BASE64_CHARS.index(char) * (64**index) for index, char in enumerate(reversed(value)))


def parse_game_actions(action_encoded: str) -> dict[str, int | str | None]:
    offset_time = base64_value(action_encoded[:2])
    action_type_id = base64_value(action_encoded[2:])
    action_type = ID_ACTION_TYPE_MAP[str(action_type_id)]
    return {"offset_time": offset_time} | action_type


def parse_game_string(b64_message: str) -> dict[str, object]:
    index = 0
    parsed = {
        key: base64_value(b64_message[index : (index := index + size)])
        for key, size in GAME_METADATA_LENGTH
    }

    game_actions = []
    game_duration = 0
    for action_index in range(index, len(b64_message), 3):
        action_encoded = b64_message[action_index : action_index + 3]
        if len(action_encoded) < 3:
            continue

        action = parse_game_actions(action_encoded)
        action_name = action["name"]
        if action_name == "end_game":
            game_duration = action["offset_time"]
            continue
        if action_name == "start_game":
            continue

        game_duration = action["offset_time"]
        game_actions.append(action)

    # The compact format stores UTC components without a timezone offset.
    date_obj = datetime(
        parsed["year"],
        parsed["month"],
        parsed["day"],
        parsed["hour"],
        parsed["minute"],
        parsed["seconds"],
        tzinfo=UTC,
    )
    players_initial_position = [
        {"id": parsed["id1"], "side": "red", "position": "attack"},
        {"id": parsed["id2"], "side": "red", "position": "defense"},
        {"id": parsed["id3"], "side": "blue", "position": "attack"},
        {"id": parsed["id4"], "side": "blue", "position": "defense"},
    ]

    return {
        "game_type": parsed["game_type"],
        "game_date": date_obj,
        "players_initial_position": players_initial_position,
        "game_actions": game_actions,
        "game_duration": game_duration,
    }
