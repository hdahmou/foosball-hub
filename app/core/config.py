from __future__ import annotations

import os
import secrets
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()

MIN_COOKIE_SECRET_BYTES = 32


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value.strip()


@dataclass(frozen=True)
class Settings:
    dbname: str
    dbuser: str
    dbpassword: str
    dbhost: str
    dbport: str
    cookie_secret_key: str
    admin_token: str
    contact_email: str

    @property
    def db_params(self) -> dict[str, str]:
        return {
            "dbname": self.dbname,
            "user": self.dbuser,
            "password": self.dbpassword,
            "host": self.dbhost,
            "port": self.dbport,
        }

    def is_valid_admin_token(self, candidate: str | None) -> bool:
        return bool(
            candidate
            and self.admin_token
            and secrets.compare_digest(candidate, self.admin_token)
        )


def get_settings() -> Settings:
    cookie_secret_key = _require_env("COOKIE_SECRET_KEY")
    if len(cookie_secret_key.encode("utf-8")) < MIN_COOKIE_SECRET_BYTES:
        raise RuntimeError(
            f"COOKIE_SECRET_KEY must be at least {MIN_COOKIE_SECRET_BYTES} bytes long"
        )

    return Settings(
        dbname=_require_env("DB_NAME"),
        dbuser=_require_env("DB_USER"),
        dbpassword=_require_env("DB_PASSWORD"),
        dbhost=_require_env("DB_HOST"),
        dbport=_require_env("DB_PORT"),
        cookie_secret_key=cookie_secret_key,
        admin_token=_require_env("ADMIN_TOKEN"),
        contact_email=_require_env("CONTACT_EMAIL"),
    )
