from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass
from urllib.parse import urlparse

from dotenv import load_dotenv


load_dotenv()

logger = logging.getLogger(__name__)


def _normalize_origin(value: str) -> str:
    value = value.strip().rstrip("/")
    parsed = urlparse(value)

    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}".lower()

    return value.lower()


def _parse_env_list(env_value: str | None) -> frozenset[str]:
    if not env_value:
        return frozenset()

    items = {item.strip() for item in env_value.split(",") if item.strip()}

    if "*" in items:
        return frozenset({"*"})

    return frozenset(_normalize_origin(item) for item in items)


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
    admin_token: str
    allowed_websites: frozenset[str]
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

    @property
    def allow_all_websites(self) -> bool:
        return "*" in self.allowed_websites

    def is_valid_admin_token(self, candidate: str | None) -> bool:
        return bool(
            candidate
            and self.admin_token
            and secrets.compare_digest(candidate, self.admin_token)
        )

    def is_allowed_origin(self, origin: str | None) -> bool:
        if self.allow_all_websites:
            return True

        if origin:
            normalized_origin = _normalize_origin(origin)
            if normalized_origin in self.allowed_websites:
                return True

            logger.warning(
                "Rejected request from disallowed origin: %s (normalized: %s)",
                origin,
                normalized_origin,
            )
            return False

        logger.warning("Rejected request without Origin header")
        return False


def get_settings() -> Settings:
    allowed_websites = _parse_env_list(_require_env("ALLOWED_WEBSITES"))
    if not allowed_websites:
        raise RuntimeError("ALLOWED_WEBSITES must contain at least one origin or '*'")

    return Settings(
        dbname=_require_env("DB_NAME"),
        dbuser=_require_env("DB_USER"),
        dbpassword=_require_env("DB_PASSWORD"),
        dbhost=_require_env("DB_HOST"),
        dbport=_require_env("DB_PORT"),
        app_client_secret_key=_require_env("APP_CLIENT_SECRET_KEY"),
        admin_token=_require_env("ADMIN_TOKEN"),
        allowed_websites=allowed_websites,
        contact_email=os.getenv("CONTACT_EMAIL", "hicham.dahmou@isc.cnrs.fr").strip() or "hicham.dahmou@isc.cnrs.fr",
    )
