from __future__ import annotations

import psycopg2.extras
from psycopg2.pool import SimpleConnectionPool


class BaseRepository:
    def __init__(
        self,
        db_pool: SimpleConnectionPool,
        *,
        autocommit: bool = False,
    ):
        self.db_pool = db_pool
        self.conn = db_pool.getconn()
        self.conn.autocommit = autocommit

    def close(self) -> None:
        self.db_pool.putconn(self.conn)

    def commit(self) -> None:
        self.conn.commit()

    def rollback(self) -> None:
        self.conn.rollback()

    def cursor(self):
        return self.conn.cursor()

    def dict_cursor(self):
        return self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
