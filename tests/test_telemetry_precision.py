import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.modules.logs.repository import Repository
from app.modules.logs.schemas import TelemetryBatchRequest, TelemetryEventRequest
from app.modules.logs.service import Service


class TelemetryPrecisionTests(unittest.TestCase):
    def test_schema_keeps_sanitized_event_properties(self):
        schema = (Path(__file__).resolve().parents[1] / "database" / "sql_db_creation.sql").read_text()

        self.assertIn("properties jsonb not null default '{}'::jsonb", schema)

    def test_service_keeps_profile_target_separate_from_viewer(self):
        service = Service.__new__(Service)
        repository = _FakeTelemetryRepository()
        service.repository = repository

        batch = TelemetryBatchRequest(
            events=[
                TelemetryEventRequest(
                    name="stats.profile_view",
                    route="/stats/player",
                    session_id="session-1",
                    page_view_id="page-1",
                    properties={
                        "profile_player_id": 12,
                        "season_id": "current",
                        "username": "Not Stored",
                        "nested": {"password": "also not stored"},
                    },
                )
            ]
        )

        accepted = service.log_telemetry_batch(
            batch,
            user={"id": 5},
            request=SimpleNamespace(url=SimpleNamespace(path="/web/events")),
        )

        self.assertEqual(accepted, 1)
        self.assertEqual(len(repository.rows), 1)
        row = repository.rows[0]
        self.assertEqual(row["player_id"], 5)
        self.assertEqual(row["event_name"], "stats.profile_view")
        self.assertEqual(row["properties"]["profile_player_id"], 12)
        self.assertEqual(row["properties"]["season_id"], "current")
        self.assertEqual(row["properties"]["session_id"], "session-1")
        self.assertEqual(row["properties"]["page_view_id"], "page-1")
        self.assertEqual(row["properties"]["username"], "[redacted]")
        self.assertEqual(row["properties"]["nested"]["password"], "[redacted]")

    def test_failed_telemetry_write_rolls_back_borrowed_connection(self):
        conn = Mock()
        batch = TelemetryBatchRequest(events=[TelemetryEventRequest(name="page.view", route="/stats")])
        with (
            Service(conn=conn) as service,
            patch.object(Repository, "log_telemetry_events", side_effect=RuntimeError("insert failed")),
            self.assertRaisesRegex(RuntimeError, "insert failed"),
        ):
            service.log_telemetry_batch(batch, user=None, request=Mock())

        conn.rollback.assert_called_once_with()
        conn.close.assert_not_called()

    def test_repository_inserts_properties_jsonb(self):
        repository = Repository.__new__(Repository)
        cursor = _FakeCursor()
        repository.cursor = lambda: cursor
        repository.commit = lambda: None

        now = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
        with patch("app.modules.logs.repository.psycopg2.extras.execute_values") as execute_values:
            accepted = repository.log_telemetry_events([
                {
                    "player_id": 5,
                    "route": "/stats/player",
                    "event_name": "stats.profile_view",
                    "time": now,
                    "properties": {"profile_player_id": 12},
                }
            ])

        self.assertEqual(accepted, 1)
        sql = execute_values.call_args.args[1]
        values = execute_values.call_args.args[2]
        self.assertIn("properties", sql)
        self.assertEqual(values[0][4].adapted, {"profile_player_id": 12})
        self.assertTrue(cursor.closed)


class _FakeTelemetryRepository:
    def __init__(self):
        self.rows = []

    def log_telemetry_events(self, rows):
        self.rows = list(rows)
        return len(self.rows)


class _FakeCursor:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


if __name__ == "__main__":
    unittest.main()
