from __future__ import annotations

from typing import Self

import psycopg2.extras
from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.db.pool import checkout_connection


class BaseRepository:
    """Own a pooled connection or borrow one without changing its configuration."""

    def __init__(
        self,
        db_pool: ThreadedConnectionPool | None = None,
        *,
        conn: connection | None = None,
        autocommit: bool = False,
    ) -> None:
        if conn is not None:
            self.db_pool = None
            self.conn = conn
            return
        if db_pool is None:
            raise ValueError("A database pool or connection is required")
        self.db_pool = db_pool
        self.conn = checkout_connection(db_pool, autocommit=autocommit)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        if self.db_pool is not None:
            self.db_pool.putconn(self.conn)
            self.db_pool = None

    def commit(self) -> None:
        self.conn.commit()

    def rollback(self) -> None:
        self.conn.rollback()

    def cursor(self):
        return self.conn.cursor()

    def dict_cursor(self):
        return self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
