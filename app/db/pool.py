from collections.abc import Iterator
from contextlib import contextmanager

from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.core.config import Settings, get_settings


def create_db_pool(
    settings: Settings | None = None,
    minconn: int = 1,
    maxconn: int = 10,
) -> ThreadedConnectionPool:
    current_settings = settings or get_settings()
    return ThreadedConnectionPool(
        minconn=minconn,
        maxconn=maxconn,
        **current_settings.db_params,
    )


def checkout_connection(db_pool: ThreadedConnectionPool, *, autocommit: bool = False) -> connection:
    """Configure a pooled connection that the caller must return with putconn."""
    conn = db_pool.getconn()
    try:
        conn.autocommit = autocommit
    except BaseException:
        db_pool.putconn(conn)
        raise
    return conn


@contextmanager
def db_connection(db_pool: ThreadedConnectionPool) -> Iterator[connection]:
    """Share one connection across services while keeping transaction control explicit."""
    conn = checkout_connection(db_pool)
    try:
        yield conn
    finally:
        db_pool.putconn(conn)
