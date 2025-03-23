import base64
import string
from datetime import datetime

from Cryptodome.Cipher import AES
from Cryptodome.Util import Padding

BASE64_CHARS = string.ascii_uppercase + string.ascii_lowercase + string.digits + "+/"

def parse_game_string(b64_message):
    def base64_value(s):
        return sum(BASE64_CHARS.index(c) * (64 ** i) for i, c in enumerate(reversed(s)))
    
    field_lengths = [("year", 2), ("month", 1), ("day", 1), ("hour", 1), ("minute", 1), ("seconds", 1), ("id1", 2), ("id2", 2), ("id3", 2), ("id4", 2), ("game_type", 2)]
    index = 0
    
    parsed = {k: base64_value(b64_message[index : (index := index + v)]) for k, v in field_lengths}

    game_actions = [{
        "offset_time": base64_value(b64_message[i:i+2]), 
        "action_type_id": base64_value(b64_message[i+2])
        } for i in range(index, len(b64_message), 3)]
    date_obj = datetime(parsed["year"], parsed["month"], parsed["day"], parsed["hour"], parsed["minute"], parsed["seconds"])
    players_obj = {"rf": parsed["id1"], "rb": parsed["id2"], "bf": parsed["id3"], "bb": parsed["id4"]}

    return {
        "game_type": parsed["game_type"],
        "game_date": date_obj,
        "game_players": players_obj,
        "game_actions": game_actions
    }


def decript_message(encripted_message, secret_key):
    block_size = 16
    cipher = AES.new(secret_key.encode('ascii'), AES.MODE_ECB)
    try:
        b64_encrypted_message = base64.b64decode(encripted_message, altchars='-_')
        decrypted_message = Padding.unpad(cipher.decrypt(b64_encrypted_message), block_size, style='pkcs7')
        b64_decrypted_message = decrypted_message.decode('ascii')
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError("Invalid base64 or padding", e)
    return b64_decrypted_message