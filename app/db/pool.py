from psycopg2.pool import SimpleConnectionPool

from app.core.config import Settings, get_settings


def create_db_pool(
    settings: Settings | None = None,
    minconn: int = 1,
    maxconn: int = 10,
) -> SimpleConnectionPool:
    current_settings = settings or get_settings()
    return SimpleConnectionPool(
        minconn=minconn,
        maxconn=maxconn,
        **current_settings.db_params,
    )
