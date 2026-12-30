from __future__ import annotations

import secrets

import bcrypt


BCRYPT_MAX_PASSWORD_BYTES = 72
RESET_PASSWORD_BYTES = 9  # 12 characters, shown in three groups of four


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


def verify_password(password: str, password_hash: str) -> bool:
    password_bytes = password.encode("utf-8")
    if not is_password_supported_by_bcrypt(password_bytes):
        return False
    return bcrypt.checkpw(password_bytes, password_hash.encode("utf-8"))


def generate_reset_password() -> str:
    return secrets.token_urlsafe(RESET_PASSWORD_BYTES)
