import logging
from typing import NoReturn

import psycopg2
from fastapi import HTTPException, status


logger = logging.getLogger(__name__)


def handle_db_error(exc: psycopg2.Error) -> NoReturn:
    logger.warning("Database request failed", exc_info=exc)
    if isinstance(exc, psycopg2.errors.UniqueViolation):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Resource already exists",
        ) from exc

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Database request failed",
    ) from exc
