from __future__ import annotations

import os
import secrets
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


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
    app_client_secret_key: str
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
    app_client_secret_key = _require_env("APP_CLIENT_SECRET_KEY")
    cookie_secret_key = _require_env("COOKIE_SECRET_KEY")
    if secrets.compare_digest(app_client_secret_key, cookie_secret_key):
        raise RuntimeError("COOKIE_SECRET_KEY must be different from APP_CLIENT_SECRET_KEY")

    return Settings(
        dbname=_require_env("DB_NAME"),
        dbuser=_require_env("DB_USER"),
        dbpassword=_require_env("DB_PASSWORD"),
        dbhost=_require_env("DB_HOST"),
        dbport=_require_env("DB_PORT"),
        app_client_secret_key=app_client_secret_key,
        cookie_secret_key=cookie_secret_key,
        admin_token=_require_env("ADMIN_TOKEN"),
        contact_email=os.getenv("CONTACT_EMAIL", "hicham.dahmou@isc.cnrs.fr").strip() or "hicham.dahmou@isc.cnrs.fr",
    )
