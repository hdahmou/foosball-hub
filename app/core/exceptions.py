import psycopg2
from fastapi import HTTPException, status


def handle_db_error(exc: Exception) -> None:
    if isinstance(exc, psycopg2.errors.UniqueViolation):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Resource already exists: {str(exc)}",
        )

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=str(exc),
    )
