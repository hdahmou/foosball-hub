import threading
from collections.abc import Hashable, Iterator
from contextlib import contextmanager

from psycopg2.extensions import connection
from psycopg2.pool import PoolError, ThreadedConnectionPool

from app.core.config import Settings, get_settings


CONNECTION_WAIT_SECONDS = 10.0


class WaitingConnectionPool(ThreadedConnectionPool):
    """Wait for a free connection when all are in use, where psycopg2 raises at once.

    A request must never ask for a second connection while it holds one: enough of
    them doing so would wait for each other. Share it with ``conn=`` instead.
    """

    def __init__(
        self,
        minconn: int,
        maxconn: int,
        *args: object,
        wait_seconds: float = CONNECTION_WAIT_SECONDS,
        **kwargs: object,
    ) -> None:
        super().__init__(minconn, maxconn, *args, **kwargs)
        self.wait_seconds = wait_seconds
        self._returned = threading.Condition(self._lock)

    def getconn(self, key: Hashable | None = None) -> connection:
        with self._returned:
            if not self._returned.wait_for(lambda: self._can_lend(key), timeout=self.wait_seconds):
                raise PoolError(f"no database connection became free within {self.wait_seconds:g} seconds")
            return self._getconn(key)

    def putconn(self, conn: connection, key: Hashable | None = None, close: bool = False) -> None:
        with self._returned:
            try:
                self._putconn(conn, key, close)
            finally:
                self._returned.notify()

    def closeall(self) -> None:
        with self._returned:
            self._closeall()
            self._returned.notify_all()

    def _can_lend(self, key: Hashable | None) -> bool:
        # A closed pool counts too, so that _getconn reports it instead of waiting in vain.
        return self.closed or key in self._used or len(self._used) < self.maxconn


def create_db_pool(
    settings: Settings | None = None,
    minconn: int = 1,
    maxconn: int = 10,
) -> ThreadedConnectionPool:
    current_settings = settings or get_settings()
    return WaitingConnectionPool(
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
