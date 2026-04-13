from __future__ import annotations

import base64

import bcrypt
from Cryptodome.Cipher import AES
from Cryptodome.Util import Padding


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def hash_password_bytes(password: bytes) -> str:
    return bcrypt.hashpw(password, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def build_reset_password(player_id: int, username: str, secret_key: str) -> bytes:
    cipher = AES.new(secret_key.encode("ascii"), AES.MODE_ECB)
    raw_password = f"ID:{player_id};Name:{username};".encode("utf-8")
    encrypted_password = cipher.encrypt(Padding.pad(raw_password, 16, style="pkcs7"))
    return base64.b64encode(encrypted_password, altchars=b"-_")
