import psycopg2
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg2.pool import SimpleConnectionPool

from app.api.dependencies import admin_or_website_required, admin_required, get_db_pool
from app.core.exceptions import handle_db_error
from app.modules.seasons.errors import ValidationError
from app.modules.seasons.schemas import SeasonCreateRequest, SeasonResponse
from app.modules.seasons.service import Service


router = APIRouter(prefix="/season", tags=["seasons"])


@router.get("/", response_model=list[SeasonResponse])
def list_seasons(
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    season_service = Service(db_pool)

    try:
        return season_service.list_seasons()
    except psycopg2.Error as exc:
        handle_db_error(exc)
    finally:
        season_service.close()


@router.post("/", response_model=SeasonResponse, status_code=status.HTTP_201_CREATED)
def create_season(
    season_data: SeasonCreateRequest,
    _: None = Depends(admin_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    season_service = Service(db_pool)

    try:
        return season_service.create_season(start_date=season_data.start_date)
    except psycopg2.Error as exc:
        handle_db_error(exc)
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    finally:
        season_service.close()
