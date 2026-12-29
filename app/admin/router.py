from __future__ import annotations

from datetime import date
from typing import Any

import psycopg2
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool
from pydantic import BaseModel, Field

from app.api.dependencies import get_db_pool
from app.core.exceptions import handle_db_error
from app.db.pool import db_connection
from app.modules.games.errors import NotFoundError as GameNotFoundError
from app.modules.games.service import Service as GameService
from app.modules.players.errors import (
    DuplicateUsernameError,
    NotFoundError as PlayerNotFoundError,
    ValidationError as PlayerValidationError,
)
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.errors import (
    NoSeasonError,
    NotFoundError as SeasonNotFoundError,
    ValidationError as SeasonValidationError,
)
from app.modules.seasons.service import Service as SeasonService
from app.web_ui.loaders import load_seasons_and_players
from app.web_ui.presenters import serialize_player, serialize_season, session_payload
from app.web_ui.security import clear_session_cookie, require_admin_user


router = APIRouter(prefix="/admin/api", tags=["admin"])


class AdminPlayerCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    is_competitive: bool = False
    is_admin: bool = False


class AdminPlayerRoleRequest(BaseModel):
    is_admin: bool


class AdminSeasonStartRequest(BaseModel):
    start_date: date


def _admin_bootstrap_payload(*, conn: connection, user: dict[str, Any]) -> dict[str, Any]:
    payload, players = load_seasons_and_players(conn, user)
    return {
        **payload,
        "players": [serialize_player(player) for player in players],
    }


@router.get("/bootstrap")
def admin_bootstrap(
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn:
            return _admin_bootstrap_payload(conn=conn, user=user)
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.post("/players", status_code=status.HTTP_201_CREATED)
def create_player(
    data: AdminPlayerCreateRequest,
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, PlayerService(conn=conn) as player_service:
            player_id = player_service.register_player(
                username=data.username,
                is_competitive=data.is_competitive,
                password=data.password,
                is_admin=data.is_admin,
            )
            return {
                "message": "Player created",
                "player_id": player_id,
                "bootstrap": _admin_bootstrap_payload(conn=conn, user=user),
            }
    except DuplicateUsernameError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except PlayerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.put("/players/{player_id}/admin-role")
def update_player_admin_role(
    player_id: int,
    data: AdminPlayerRoleRequest,
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, PlayerService(conn=conn) as player_service:
            player_service.update_admin_status(
                player_id=player_id,
                is_admin=data.is_admin,
                actor_player_id=int(user["id"]),
            )
            return {
                "message": "Admin role updated",
                "bootstrap": _admin_bootstrap_payload(conn=conn, user=user),
            }
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PlayerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.post("/players/{player_id}/reset-password")
def reset_player_password(
    player_id: int,
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, PlayerService(conn=conn) as player_service:
            reset = player_service.reset_password(player_id=player_id)
            return {
                "message": f"Password reset for {reset['username']}",
                "username": reset["username"],
                "qr_code_content": reset["qr_code_content"],
                "bootstrap": _admin_bootstrap_payload(conn=conn, user=user),
            }
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PlayerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.delete("/players/{player_id}")
def delete_player(
    player_id: int,
    request: Request,
    response: Response,
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, PlayerService(conn=conn) as player_service:
            deleted = player_service.deactivate_player(
                player_id=player_id,
                actor_player_id=int(user["id"]),
            )
            if deleted["is_self"]:
                clear_session_cookie(request, response)
                return {
                    "message": "Your account was deactivated",
                    "me": session_payload(user=None),
                    "self_deleted": True,
                }
            return {
                "message": f"Player {deleted['username']} deactivated",
                "player_id": deleted["id"],
                "bootstrap": _admin_bootstrap_payload(conn=conn, user=user),
            }
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PlayerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.post("/seasons", status_code=status.HTTP_201_CREATED)
def create_season(
    data: AdminSeasonStartRequest,
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, SeasonService(conn=conn) as season_service:
            season = season_service.create_season(start_date=data.start_date)
            return {
                "message": "Season created",
                "season": serialize_season(season),
                "bootstrap": _admin_bootstrap_payload(conn=conn, user=user),
            }
    except (SeasonValidationError, NoSeasonError, SeasonNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.put("/seasons/{season_id}/start-date")
def reschedule_season(
    season_id: int,
    data: AdminSeasonStartRequest,
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, SeasonService(conn=conn) as seasons:
            season = seasons.reschedule_season(season_id, data.start_date)
            return {
                "message": f"Season {season_id} starts on {season['start_date']} (UTC).",
                "season": serialize_season(season),
                "bootstrap": _admin_bootstrap_payload(conn=conn, user=user),
            }
    except SeasonNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SeasonValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.delete("/games/{game_id}")
def delete_game(
    game_id: int,
    user: dict[str, Any] = Depends(require_admin_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, GameService(conn=conn) as game_service:
            game_service.delete_game(game_id=game_id)
            return {
                "message": f"Game {game_id} deleted",
                "bootstrap": _admin_bootstrap_payload(conn=conn, user=user),
            }
    except GameNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
