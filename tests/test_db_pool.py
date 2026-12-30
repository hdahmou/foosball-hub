import unittest
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch

from psycopg2.pool import PoolError, ThreadedConnectionPool

from app.db.pool import WaitingConnectionPool, create_db_pool, db_connection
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


class WaitingConnectionPoolTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("psycopg2.connect", side_effect=lambda **_: Mock()))
        self.threads = self.enterContext(ThreadPoolExecutor())

    def assert_waiting(self, request):
        with self.assertRaises(FutureTimeoutError):
            request.result(timeout=0.05)

    def test_app_pool_waits(self):
        self.assertIsInstance(create_db_pool(settings=SimpleNamespace(db_params={})), WaitingConnectionPool)

    def test_request_waits_until_a_connection_is_returned(self):
        pool = WaitingConnectionPool(0, 1, wait_seconds=5)
        held = pool.getconn()
        request = self.threads.submit(pool.getconn)
        self.assert_waiting(request)

        pool.putconn(held)

        self.assertIsNotNone(request.result(timeout=5))

    def test_more_requests_than_connections_all_succeed(self):
        pool = WaitingConnectionPool(0, 2, wait_seconds=5)

        def request(number):
            with db_connection(pool):
                self.assertLessEqual(len(pool._used), 2)
                return number

        self.assertEqual(list(self.threads.map(request, range(50))), list(range(50)))
        self.assertEqual(pool._used, {})

    def test_request_gives_up_after_the_waiting_time(self):
        pool = WaitingConnectionPool(0, 1, wait_seconds=0.01)
        pool.getconn()
        with self.assertRaisesRegex(PoolError, "no database connection became free"):
            pool.getconn()

    def test_closing_the_pool_wakes_waiting_requests(self):
        pool = WaitingConnectionPool(0, 1, wait_seconds=5)
        pool.getconn()
        request = self.threads.submit(pool.getconn)
        self.assert_waiting(request)

        pool.closeall()

        with self.assertRaisesRegex(PoolError, "closed"):
            request.result(timeout=5)


if __name__ == "__main__":
    unittest.main()
