import unittest
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock

from psycopg2.pool import ThreadedConnectionPool

from app.db.pool import create_db_pool, db_connection
from app.db.repository import BaseRepository
from app.modules.games.service import Service as GameService
from app.modules.logs.service import Service as LogService
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.service import Service as SeasonService


class DatabasePoolTests(unittest.TestCase):
    def setUp(self):
        self.pool = Mock(spec=ThreadedConnectionPool)
        self.conn = self.pool.getconn.return_value

    def test_create_db_pool_is_thread_safe(self):
        pool = create_db_pool(settings=SimpleNamespace(db_params={}), minconn=0)
        self.addCleanup(pool.closeall)
        self.assertIsInstance(pool, ThreadedConnectionPool)

    def test_services_share_one_connection_until_owner_exits(self):
        with db_connection(self.pool) as conn:
            self.assertIs(conn, self.conn)
            self.assertFalse(conn.autocommit)
            for service_class in (GameService, PlayerService, SeasonService, LogService):
                with self.subTest(service=service_class.__module__):
                    with service_class(conn=conn) as service:
                        self.assertIs(service.repository.conn, conn)
                    self.pool.putconn.assert_not_called()
                    conn.close.assert_not_called()

        self.pool.getconn.assert_called_once_with()
        self.pool.putconn.assert_called_once_with(self.conn)

    def test_shared_connection_is_returned_on_error(self):
        with self.assertRaisesRegex(RuntimeError, "query failed"):
            with db_connection(self.pool) as conn, PlayerService(conn=conn):
                raise RuntimeError("query failed")

        self.pool.putconn.assert_called_once_with(self.conn)

    def test_borrowed_connection_is_left_untouched_even_with_a_pool(self):
        self.conn.autocommit = True
        with BaseRepository(self.pool, conn=self.conn) as repository:
            self.assertIs(repository.conn, self.conn)

        self.assertTrue(self.conn.autocommit)
        self.pool.getconn.assert_not_called()
        self.pool.putconn.assert_not_called()
        self.conn.close.assert_not_called()

    def test_repository_returns_owned_connection_only_once(self):
        with BaseRepository(self.pool) as repository:
            self.assertIs(repository.conn, self.conn)
        repository.close()

        self.pool.putconn.assert_called_once_with(self.conn)

    def test_service_returns_owned_connection_on_error(self):
        with self.assertRaisesRegex(RuntimeError, "query failed"):
            with GameService(self.pool):
                raise RuntimeError("query failed")

        self.pool.putconn.assert_called_once_with(self.conn)

    def test_checkout_setup_failure_returns_connection(self):
        type(self.conn).autocommit = PropertyMock(side_effect=RuntimeError("setup failed"))
        with self.assertRaisesRegex(RuntimeError, "setup failed"):
            BaseRepository(self.pool)

        self.pool.putconn.assert_called_once_with(self.conn)


if __name__ == "__main__":
    unittest.main()
