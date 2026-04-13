from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from psycopg2.pool import SimpleConnectionPool

from app.api.dependencies import admin_required, get_db_pool
from app.jobs.rebuild_cache import rebuild_cache_task
from app.modules.cache.service import Service


router = APIRouter(prefix="/cache", tags=["cache"])


@router.delete("/clear", response_model=dict[str, Any])
def clear_cache(
    _: None = Depends(admin_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    cache_service = Service(db_pool)

    try:
        deleted_count = cache_service.clear_all_cache()
        return {"message": f"Cleared {deleted_count} cache entries"}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error clearing cache: {str(exc)}",
        )
    finally:
        cache_service.close()


@router.post("/rebuild", response_model=dict[str, Any])
def rebuild_cache(
    background_tasks: BackgroundTasks,
    _: None = Depends(admin_required),
    db_pool: SimpleConnectionPool = Depends(get_db_pool),
):
    background_tasks.add_task(rebuild_cache_task, db_pool)
    return {"message": "Cache rebuild started in background. Check logs for progress."}
