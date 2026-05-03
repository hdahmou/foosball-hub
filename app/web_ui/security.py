from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, HTTPException, Request, Response, status

from psycopg2.pool import SimpleConnectionPool

from app.api.dependencies import get_db_pool, get_settings
from app.core.config import Settings
from app.modules.players.repository import Repository as PlayerRepository


SESSION_COOKIE_NAME = "foosball_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 30


@dataclass(frozen=True)
class SessionTokenResult:
    user: dict[str, Any] | None
    should_clear_cookie: bool = False


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}".encode("ascii"))


def _sign(payload: str, secret: str) -> str:
    return _b64encode(hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest())


def create_session_token(user: dict[str, Any], secret: str) -> str:
    now = int(time.time())
    payload = {
        "id": int(user["id"]),
        "username": str(user["username"]),
        "is_competitive": bool(user.get("is_competitive")),
        "is_admin": bool(user.get("is_admin")),
        "iat": now,
        "exp": now + SESSION_MAX_AGE_SECONDS,
    }
    payload_b64 = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{payload_b64}.{_sign(payload_b64, secret)}"


def parse_session_token(token: str | None, secret: str) -> SessionTokenResult:
    if token is None:
        return SessionTokenResult(user=None, should_clear_cookie=False)

    if not token or "." not in token:
        return SessionTokenResult(user=None, should_clear_cookie=True)

    payload_b64, signature = token.split(".", 1)
    expected = _sign(payload_b64, secret)
    if not hmac.compare_digest(signature, expected):
        return SessionTokenResult(user=None, should_clear_cookie=True)

    try:
        payload = json.loads(_b64decode(payload_b64).decode("utf-8"))
        if not isinstance(payload, dict):
            return SessionTokenResult(user=None, should_clear_cookie=True)
        if int(payload.get("exp", 0)) < int(time.time()):
            return SessionTokenResult(user=None, should_clear_cookie=True)

        user = {
            "id": int(payload["id"]),
            "username": str(payload["username"]),
            "is_competitive": bool(payload.get("is_competitive")),
            "is_admin": bool(payload.get("is_admin")),
        }
    except (binascii.Error, KeyError, TypeError, UnicodeDecodeError, ValueError, json.JSONDecodeError):
        return SessionTokenResult(user=None, should_clear_cookie=True)

    return SessionTokenResult(user=user)


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, samesite="lax")


def mark_session_cookie_for_clear(request: Request) -> None:
    request.state.clear_session_cookie = True


def should_clear_session_cookie(request: Request) -> bool:
    return bool(getattr(request.state, "clear_session_cookie", False))


def _session_clear_headers(request: Request) -> dict[str, str] | None:
    if not should_clear_session_cookie(request):
        return None

    response = Response()
    clear_session_cookie(response)
    return {"Set-Cookie": response.headers["set-cookie"]}


def optional_web_user(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any] | None:
    session = parse_session_token(request.cookies.get(SESSION_COOKIE_NAME), settings.cookie_secret_key)
    if session.should_clear_cookie:
        mark_session_cookie_for_clear(request)
        clear_session_cookie(response)

    if session.user is None:
        return None

    repository = PlayerRepository(db_pool)
    try:
        current_user = repository.get_player_profile_meta(int(session.user["id"]))
    finally:
        repository.close()

    if current_user is None:
        mark_session_cookie_for_clear(request)
        clear_session_cookie(response)
        return None

    return {
        "id": int(current_user["id"]),
        "username": str(current_user["username"]),
        "is_competitive": bool(current_user.get("is_competitive")),
        "is_admin": bool(current_user.get("is_admin")),
    }


def require_web_user(
    request: Request,
    user: dict[str, Any] | None = Depends(optional_web_user),
) -> dict[str, Any]:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Login required",
            headers=_session_clear_headers(request),
        )
    return user


def require_admin_user(
    request: Request,
    user: dict[str, Any] | None = Depends(optional_web_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Login required",
            headers=_session_clear_headers(request),
        )

    repository = PlayerRepository(db_pool)
    try:
        current_user = repository.get_player_profile_meta(int(user["id"]))
    finally:
        repository.close()

    if current_user is None:
        mark_session_cookie_for_clear(request)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Login required",
            headers=_session_clear_headers(request),
        )

    if not bool(current_user.get("is_admin")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")

    return {
        "id": int(current_user["id"]),
        "username": str(current_user["username"]),
        "is_competitive": bool(current_user.get("is_competitive")),
        "is_admin": True,
    }
