import base64
import json
import pprint
import string
from datetime import datetime

from Cryptodome.Cipher import AES
from Cryptodome.Util import Padding


BASE64_CHARS = string.ascii_uppercase + string.ascii_lowercase + string.digits + "-_"
GAME_METADATA_LENGTH = [("year", 2), ("month", 1), ("day", 1), ("hour", 1), ("minute", 1), ("seconds", 1), ("id1", 2), ("id2", 2), ("id3", 2), ("id4", 2), ("game_type", 1)]
ID_ACTION_TYPE_MAP = json.load(open('id_action_type_map.json', encoding='utf-8-sig'))


def decrypt_message(encrypted_message, secret_key):
    block_size = 16
    cipher = AES.new(secret_key.encode('ascii'), AES.MODE_ECB)
    try:
        b64_encrypted_message = base64.b64decode(encrypted_message, altchars='-_')
        decrypted_message = Padding.unpad(cipher.decrypt(b64_encrypted_message), block_size, style='pkcs7')
        b64_decrypted_message = decrypted_message.decode('ascii')
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError("Invalid base64 or padding", e)
    return b64_decrypted_message


def base64_value(s):
    return sum(BASE64_CHARS.index(c) * (64 ** i) for i, c in enumerate(reversed(s)))


def parse_game_actions(action_encoded):
    offset_time = base64_value(action_encoded[:2])
    action_type_id = base64_value(action_encoded[2:])
    action_type = ID_ACTION_TYPE_MAP[str(action_type_id)]

    if action_type["name"] in ["start_game", "end_game"]:
        return None

    return {
        "offset_time": offset_time
    } | action_type


def parse_game_string(encrypted_message, secret_key):
    b64_message = decrypt_message(encrypted_message=encrypted_message, secret_key=secret_key)

    index = 0
    parsed = {
        k: base64_value(b64_message[index: (index := index + v)])
        for k, v in GAME_METADATA_LENGTH
    }

    game_actions = []
    for i in range(index, len(b64_message), 3):
        action_encoded = b64_message[i:i+3]
        action = parse_game_actions(action_encoded)
        if action:
            game_actions.append(action)

    date_obj = datetime(parsed["year"], parsed["month"], parsed["day"], parsed["hour"], parsed["minute"], parsed["seconds"])
    players_initial_position = [
        {
            "id": parsed["id1"],
            "side": "red",
            "position": "attack"
        },
        {
            "id": parsed["id2"],
            "side": "red",
            "position": "defense"
        },
        {
            "id": parsed["id3"],
            "side": "blue",
            "position": "attack"
        },
        {
            "id": parsed["id4"],
            "side": "blue",
            "position": "defense"
        }
    ]

    return {
        "game_type": parsed["game_type"],
        "game_date": date_obj,
        "players_initial_position": players_initial_position,
        "game_actions": game_actions,
    }


""" v = parse_game_string(
    encrypted_message="Or5QmU9WYjgiEaI5hntB_w-Wld1nPllfUapAxShCmmd-ur-n7QkAea-dtmnMc1tA4Ae2-HPB8z6SBtxuX8O2r4XpVm_pIp0Z6qs1n5LKapCmZk2JfHEp3JdTvp38I6lR6diKFGNJUPkdwZ3ken2M5ZbQlzub0lpS5nzIPjB923TkwX1mfalhWH1U6m4UrCP1JeVSgme3DKWZi_TsyEwwHmPooYdYiP-qVByyw1ytr3k6pOA8918m0aVHlpUkSMzMF2NZAb6b0nc5WC_Z0K_lcCjXZ5tjqCtsVbrBg7BLLmEqbdeW3SQlU7524jhLs71p", 
    secret_key="ThMulhollandBlue")
pprint.pp(v)

GameProcessor = GameProcessor()
GameProcessor.insert(v["game_type"], v["game_date"], v["game_actions"], v["players_initial_position"]) """