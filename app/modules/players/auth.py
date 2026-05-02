from __future__ import annotations

import base64

import bcrypt
from Cryptodome.Cipher import AES
from Cryptodome.Util import Padding


BCRYPT_MAX_PASSWORD_BYTES = 72


def password_byte_length(password: str | bytes) -> int:
    if isinstance(password, bytes):
        return len(password)
    return len(password.encode("utf-8"))


def is_password_supported_by_bcrypt(password: str | bytes) -> bool:
    return password_byte_length(password) <= BCRYPT_MAX_PASSWORD_BYTES


def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")
    if not is_password_supported_by_bcrypt(password_bytes):
        raise ValueError(f"Password cannot be longer than {BCRYPT_MAX_PASSWORD_BYTES} bytes")
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("utf-8")


def hash_password_bytes(password: bytes) -> str:
    if not is_password_supported_by_bcrypt(password):
        raise ValueError(f"Password cannot be longer than {BCRYPT_MAX_PASSWORD_BYTES} bytes")
    return bcrypt.hashpw(password, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    password_bytes = password.encode("utf-8")
    if not is_password_supported_by_bcrypt(password_bytes):
        return False
    return bcrypt.checkpw(password_bytes, password_hash.encode("utf-8"))


def get_init_password(player_id: int, username: str, secret_key: str) -> bytes:
    cipher = AES.new(secret_key.encode("ascii"), AES.MODE_ECB)
    raw_password = f"ID:{player_id};Name:{username};".encode("utf-8")
    encrypted_password = cipher.encrypt(Padding.pad(raw_password, 16, style="pkcs7"))
    return base64.b64encode(encrypted_password, altchars=b"-_")
