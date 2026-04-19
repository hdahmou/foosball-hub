from typing import Any

import psycopg2
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg2.pool import SimpleConnectionPool

from app.api.dependencies import admin_or_website_required, admin_required, get_db_pool, get_settings
from app.core.config import Settings
from app.core.exceptions import handle_db_error
from app.modules.players.errors import (
    AuthenticationError,
    DuplicateUsernameError,
    NotFoundError,
    ValidationError,
)
from app.modules.players.schemas import (
    CompetitiveStatusUpdate,
    MessageResponse,
    PasswordUpdate,
    PasswordResetResponse,
    PlayerLoginResponse,
    PlayerProfileResponse,
    PlayerQrIdResponse,
    PlayerRegistration,
    PlayerRegistrationResponse,
    UserLogin,
)
from app.modules.players.service import Service
from app.modules.seasons.errors import NoSeasonError, NotFoundError as SeasonNotFoundError


router = APIRouter(prefix="/player", tags=["players"])


@router.get("/", response_model=list[dict[str, Any]])
def get_history_players(
    competitive: bool = Query(False, description="Filter for competitive players only"),
    season_id: int | None = Query(
        None,
        description="Season ID. Used when competitive=true. Defaults to the latest season.",
    ),
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    player_service = Service(db_pool)

    try:
        if competitive:
            return player_service.get_players_elo(season_id=season_id)
        return player_service.get_players()
    except psycopg2.Error as exc:
        handle_db_error(exc)
    except SeasonNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except NoSeasonError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    finally:
        player_service.close()


@router.get("/{player_id}/profile", response_model=PlayerProfileResponse)
def get_player_profile(
    player_id: int,
    season_id: int | None = Query(None, description="Season ID. Defaults to the latest season."),
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    player_service = Service(db_pool)

    try:
        return player_service.get_player_profile(player_id, season_id=season_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except SeasonNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except NoSeasonError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.get("/{player_id}/qr_id", response_model=PlayerQrIdResponse)
def get_qr_id(
    player_id: int,
    _: None = Depends(admin_or_website_required),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    player_service = Service(db_pool)

    try:
        return player_service.get_qr_id(
            player_id=player_id,
            secret_key=settings.app_client_secret_key,
        )
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.post("/register", response_model=PlayerRegistrationResponse)
def register_player(
    player_data: PlayerRegistration,
    _: None = Depends(admin_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    player_service = Service(db_pool)

    try:
        player_id = player_service.register_player(
            username=player_data.username,
            is_competitive=player_data.is_competitive,
            password=player_data.password,
        )
        return {"message": "Player added successfully", "id": player_id}
    except (ValidationError, DuplicateUsernameError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.post("/login", response_model=PlayerLoginResponse)
def login(
    login_data: UserLogin,
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    player_service = Service(db_pool)

    try:
        return player_service.login(
            username=login_data.username,
            password=login_data.password,
        )
    except (NotFoundError, AuthenticationError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.put("/update_password", response_model=MessageResponse)
def update_password(
    data: PasswordUpdate,
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    player_service = Service(db_pool)

    try:
        player_service.update_password(
            player_id=data.id,
            current_password=data.current_password,
            new_password=data.new_password,
        )
        return {"message": "Password updated successfully"}
    except (NotFoundError, AuthenticationError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.get("/reset_password/{player_id}", response_model=PasswordResetResponse)
def reset_password(
    player_id: int,
    _: None = Depends(admin_required),
    settings: Settings = Depends(get_settings),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    player_service = Service(db_pool)

    try:
        reset_result = player_service.reset_password(
            player_id=player_id,
            secret_key=settings.app_client_secret_key,
        )
        return {
            "message": (
                "Password reset successfully for user: "
                f"{reset_result['username']} with id: {player_id}"
            ),
            "qr_code_content": reset_result["qr_code_content"],
        }
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()


@router.put("/update_competitive", response_model=MessageResponse)
def update_competitive(
    data: CompetitiveStatusUpdate,
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    player_service = Service(db_pool)

    try:
        player_service.update_competitive_status(
            player_id=data.id,
            is_competitive=data.is_competitive,
        )
        return {"message": "Competitive status updated successfully"}
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        player_service.close()
