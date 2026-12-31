from __future__ import annotations

import time
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import APIKeyCookie
from psycopg2.pool import ThreadedConnectionPool

from app.api.dependencies import get_db_pool, get_settings
from app.core.config import Settings
from app.modules.players.repository import Repository as PlayerRepository


SESSION_COOKIE_NAME = "foosball_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 30
SESSION_ISSUER = "foosball-hub"
session_cookie = APIKeyCookie(name=SESSION_COOKIE_NAME, auto_error=False)


def create_session_token(player_id: int, secret: str) -> str:
    now = int(time.time())
    payload = {
        "sub": str(player_id),
        "iat": now,
        "exp": now + SESSION_MAX_AGE_SECONDS,
        "typ": "session",
        "iss": SESSION_ISSUER,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def parse_session_token(token: str, secret: str) -> int | None:
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            issuer=SESSION_ISSUER,
            options={"require": ["exp", "sub", "iat"]},
        )
        player_id = int(payload["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None

    if payload.get("typ") != "session" or str(player_id) != payload["sub"] or player_id <= 0:
        return None
    return player_id


def _is_https(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "").partition(",")[0].strip()
    return request.url.scheme == "https" or forwarded_proto.lower() == "https"


def set_session_cookie(request: Request, response: Response, *, player_id: int, secret: str) -> None:
    response.set_cookie(
        SESSION_COOKIE_NAME,
        create_session_token(player_id, secret),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
    )


def clear_session_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
    )


def optional_web_user(
    request: Request,
    response: Response,
    token: str | None = Depends(session_cookie),
    settings: Settings = Depends(get_settings),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any] | None:
    # APIKeyCookie returns None for both missing and empty cookies. Clear empty ones.
    if token is None and SESSION_COOKIE_NAME not in request.cookies:
        return None

    player_id = parse_session_token(token, settings.cookie_secret_key) if token else None
    user = None
    if player_id is not None:
        with PlayerRepository(db_pool) as repository:
            user = repository.get_player_profile_meta(player_id)

    if user is None:
        clear_session_cookie(request, response)
        return None
    return dict(user)


def require_web_user(
    response: Response,
    user: dict[str, Any] | None = Depends(optional_web_user),
) -> dict[str, Any]:
    if user is None:
        # FastAPI builds a separate response for HTTPException.
        cookie = response.headers.get("set-cookie")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Login required",
            headers={"Set-Cookie": cookie} if cookie else None,
        )
    return user


def require_competitive_user(
    user: dict[str, Any] = Depends(require_web_user),
) -> dict[str, Any]:
    if not bool(user.get("is_competitive")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The leaderboard is for competitive players",
        )
    return user


def require_admin_user(
    user: dict[str, Any] = Depends(require_web_user),
) -> dict[str, Any]:
    if not bool(user.get("is_admin")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user
