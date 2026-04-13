import psycopg2
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg2.pool import SimpleConnectionPool

from app.api.dependencies import admin_or_website_required, get_db_pool
from app.core.exceptions import handle_db_error
from app.modules.logs.service import Service
from app.modules.logs.schemas import ResourceLogRequest


router = APIRouter(prefix="/log", tags=["logs"])


@router.post("/", status_code=status.HTTP_204_NO_CONTENT)
def log_resource_accessed(
    log_data: ResourceLogRequest,
    _: None = Depends(admin_or_website_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    log_service = Service(db_pool)

    try:
        log_service.log_requested_resource(
            player_id=log_data.id_player,
            requested_ressource=log_data.requested_ressource,
        )
        return
    except psycopg2.Error as exc:
        handle_db_error(exc)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )
    finally:
        log_service.close()
