import psycopg2
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg2.pool import SimpleConnectionPool

from app.api.dependencies import admin_or_website_required, admin_required, get_db_pool
from app.core.exceptions import handle_db_error
from app.modules.games.errors import InvalidMessageError, NotFoundError
from app.modules.games.schemas import (
    AddGameRequest,
    GameCreatedResponse,
    GameSummaryResponse,
    GameTimelineResponse,
    MessageResponse,
)
from app.modules.games.service import Service
from app.modules.seasons.errors import NoSeasonError, NotFoundError as SeasonNotFoundError


router = APIRouter(prefix="/game", tags=["games"])


@router.post("/add", response_model=GameCreatedResponse)
def add_game(
    game_request: AddGameRequest,
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    game_service = Service(db_pool)

    try:
        game_id = game_service.add_game(game_request.b64_message)
        return {"game_id": game_id}
    except psycopg2.Error as exc:
        handle_db_error(exc)
    except NoSeasonError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    except InvalidMessageError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    finally:
        game_service.close()


@router.delete("/{game_id}", response_model=MessageResponse)
def delete_game(
    game_id: int,
    _: None = Depends(admin_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    game_service = Service(db_pool)

    try:
        game_service.delete_game(game_id=game_id)
        return {"message": f"Game {game_id} deleted successfully"}
    except psycopg2.Error as exc:
        handle_db_error(exc)
    except NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    finally:
        game_service.close()


@router.get("/timeline/{game_id}", response_model=GameTimelineResponse)
def get_game_timeline(
    game_id: int,
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    game_service = Service(db_pool)

    try:
        response = game_service.get_game_timeline(game_id=game_id)
        if response is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
        return response
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        game_service.close()


@router.get("/summary/{game_id}", response_model=GameSummaryResponse)
def get_game_summary(
    game_id: int,
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    game_service = Service(db_pool)

    try:
        response = game_service.get_game_summary(game_id=game_id)
        if response is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
        return response
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        game_service.close()


@router.get("/history", response_model=list[GameSummaryResponse])
def get_all_games(
    player_id: int | None = Query(None, description="Filter for player ID"),
    season_id: int | None = Query(None, description="Season ID. Defaults to the latest season."),
    page: int | None = Query(
        None,
        ge=1,
        description="Page number (1-indexed). Only used when page_size is set.",
    ),
    page_size: int | None = Query(
        None,
        ge=1,
        description="Items per page. When omitted, all games are returned.",
    ),
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    game_service = Service(db_pool)

    try:
        return game_service.get_all_games_summary(
            player_id=player_id,
            season_id=season_id,
            page=page,
            page_size=page_size,
        )
    except psycopg2.Error as exc:
        handle_db_error(exc)
    except SeasonNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except NoSeasonError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    finally:
        game_service.close()
