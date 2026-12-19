import unittest

import psycopg2
from fastapi import HTTPException

from app.core.exceptions import handle_db_error


class DatabaseErrorTests(unittest.TestCase):
    def test_database_details_are_logged_only_on_the_server(self):
        cases = (
            (psycopg2.errors.UniqueViolation, 409, "Resource already exists"),
            (psycopg2.OperationalError, 400, "Database request failed"),
        )
        for error_type, status, message in cases:
            with self.subTest(error=error_type):
                error = error_type('constraint "player_name_key" on table "player"')
                with self.assertLogs("app.core.exceptions", level="WARNING") as logs:
                    with self.assertRaises(HTTPException) as raised:
                        handle_db_error(error)

                self.assertEqual(raised.exception.status_code, status)
                self.assertEqual(raised.exception.detail, message)
                self.assertIn(str(error), logs.output[0])


if __name__ == "__main__":
    unittest.main()
