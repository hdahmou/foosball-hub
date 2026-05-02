from __future__ import annotations

from datetime import date, datetime
from typing import Any

import psycopg2
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from psycopg2.pool import SimpleConnectionPool

from app.api.dependencies import get_db_pool, get_settings, website_required
from app.core.config import Settings
from app.core.exceptions import handle_db_error
from app.modules.games.errors import NotFoundError as GameNotFoundError
from app.modules.games.service import Service as GameService
from app.modules.players.errors import DuplicateUsernameError, NotFoundError as PlayerNotFoundError, ValidationError as PlayerValidationError
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.errors import NoSeasonError, NotFoundError as SeasonNotFoundError, ValidationError as SeasonValidationError
from app.modules.seasons.service import Service as SeasonService
from app.web_ui.security import SESSION_COOKIE_NAME, require_admin_user


router = APIRouter(prefix="/admin/api", tags=["admin"])


class AdminPlayerCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    is_competitive: bool = False
    is_admin: bool = False


class AdminPlayerRoleRequest(BaseModel):
    is_admin: bool


class AdminSeasonCreateRequest(BaseModel):
    start_date: date


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _player_id(player: dict[str, Any]) -> int:
    return _as_int(player.get("id", player.get("player_id")))


def _serialize_player(player: dict[str, Any]) -> dict[str, Any]:
    player_id = _player_id(player)
    return {
        "id": player_id,
        "username": str(player.get("username") or f"Player {player_id}"),
        "elo_score": _as_float(player.get("elo_score"), 1000.0) if player.get("elo_score") is not None else None,
        "is_competitive": bool(player.get("is_competitive", player.get("elo_score") is not None)),
        "is_admin": bool(player.get("is_admin")),
    }


def _user_payload(user: dict[str, Any] | None, *, current_elo: float | None = None) -> dict[str, Any] | None:
    if user is None:
        return None
    is_competitive = bool(user.get("is_competitive"))
    payload: dict[str, Any] = {
        "id": int(user["id"]),
        "username": str(user["username"]),
        "is_competitive": is_competitive,
        "is_admin": bool(user.get("is_admin")),
    }
    if is_competitive and current_elo is not None:
        payload["current_elo"] = round(float(current_elo), 1)
    return payload


def _current_elo_for_user(
    db_pool: SimpleConnectionPool,
    user: dict[str, Any] | None,
    season_id: int | None = None,
) -> float | None:
    if user is None or not bool(user.get("is_competitive")):
        return None
    player_service = PlayerService(db_pool)
    try:
        return player_service.get_player_current_elo(int(user["id"]), season_id=season_id)
    except Exception:
        return None
    finally:
        player_service.close()


def _session_payload(
    *,
    db_pool: SimpleConnectionPool,
    user: dict[str, Any] | None,
    season_id: int | None = None,
) -> dict[str, Any]:
    return {
        "authenticated": user is not None,
        "user": _user_payload(user, current_elo=_current_elo_for_user(db_pool, user, season_id)),
    }


def _serialize_season(season: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": _as_int(season.get("id")),
        "start_date": _safe_date(season.get("start_date")),
        "end_date": _safe_date(season.get("end_date")),
    }


def _admin_bootstrap_payload(
    *,
    db_pool: SimpleConnectionPool,
    user: dict[str, Any],
) -> dict[str, Any]:
    season_service = SeasonService(db_pool)
    player_service = PlayerService(db_pool)
    try:
        seasons = season_service.list_seasons()
        players = player_service.get_players()
        return {
            "me": _session_payload(db_pool=db_pool, user=user),
            "players": [_serialize_player(player) for player in players],
            "seasons": [_serialize_season(season) for season in seasons],
        }
    finally:
        season_service.close()
        player_service.close()


@router.get("/bootstrap")
def admin_bootstrap(
    _: None = Depends(website_required),
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        return _admin_bootstrap_payload(db_pool=db_pool, user=user)
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.post("/players", status_code=status.HTTP_201_CREATED)
def create_player(
    data: AdminPlayerCreateRequest,
    _: None = Depends(website_required),
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    try:
        player_id = player_service.register_player(
            username=data.username,
            is_competitive=data.is_competitive,
            password=data.password,
            is_admin=data.is_admin,
        )
        return {
            "message": "Player created",
            "player_id": player_id,
            "bootstrap": _admin_bootstrap_payload(db_pool=db_pool, user=user),
        }
    except DuplicateUsernameError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except PlayerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.put("/players/{player_id}/admin-role")
def update_player_admin_role(
    player_id: int,
    data: AdminPlayerRoleRequest,
    _: None = Depends(website_required),
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    try:
        player_service.update_admin_status(
            player_id=player_id,
            is_admin=data.is_admin,
            actor_player_id=int(user["id"]),
        )
        return {
            "message": "Admin role updated",
            "bootstrap": _admin_bootstrap_payload(db_pool=db_pool, user=user),
        }
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PlayerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.post("/players/{player_id}/reset-password")
def reset_player_password(
    player_id: int,
    _: None = Depends(website_required),
    user: dict[str, Any] = Depends(require_admin_user),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    try:
        reset = player_service.reset_password(player_id=player_id, secret_key=settings.app_client_secret_key)
        return {
            "message": f"Password reset for {reset['username']}",
            "username": reset["username"],
            "qr_code_content": reset["qr_code_content"],
            "bootstrap": _admin_bootstrap_payload(db_pool=db_pool, user=user),
        }
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PlayerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.delete("/players/{player_id}")
def delete_player(
    player_id: int,
    response: Response,
    _: None = Depends(website_required),
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    player_service = PlayerService(db_pool)
    try:
        deleted = player_service.deactivate_player(
            player_id=player_id,
            actor_player_id=int(user["id"]),
        )
        if deleted["is_self"]:
            response.delete_cookie(SESSION_COOKIE_NAME, samesite="lax")
            return {
                "message": "Your account was deactivated",
                "me": _session_payload(db_pool=db_pool, user=None),
                "self_deleted": True,
            }
        return {
            "message": f"Player {deleted['username']} deactivated",
            "player_id": deleted["id"],
            "bootstrap": _admin_bootstrap_payload(db_pool=db_pool, user=user),
        }
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PlayerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.post("/seasons", status_code=status.HTTP_201_CREATED)
def create_season(
    data: AdminSeasonCreateRequest,
    _: None = Depends(website_required),
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    season_service = SeasonService(db_pool)
    try:
        season = season_service.create_season(start_date=data.start_date)
        return {
            "message": "Season created",
            "season": _serialize_season(season),
            "bootstrap": _admin_bootstrap_payload(db_pool=db_pool, user=user),
        }
    except (SeasonValidationError, NoSeasonError, SeasonNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        season_service.close()


@router.delete("/games/{game_id}")
def delete_game(
    game_id: int,
    _: None = Depends(website_required),
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    game_service = GameService(db_pool)
    try:
        game_service.delete_game(game_id=game_id)
        return {
            "message": f"Game {game_id} deleted",
            "bootstrap": _admin_bootstrap_payload(db_pool=db_pool, user=user),
        }
    except GameNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        game_service.close()
