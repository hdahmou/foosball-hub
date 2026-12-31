import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import bootstrap_database


class BootstrapMigrationsTests(unittest.TestCase):
    def test_applies_only_pending_migrations_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            migrations = Path(tmp)
            (migrations / "001_first.sql").write_text("CREATE INDEX IF NOT EXISTS idx_a ON public.game (id);\n")
            (migrations / "002_second.sql").write_text("CREATE INDEX IF NOT EXISTS idx_b ON public.game (fk_season);\n")
            (migrations / "003_third.sql").write_text("CREATE INDEX IF NOT EXISTS idx_c ON public.action (fk_player_game);\n")

            conn = _fake_conn(already_applied=["001_first.sql"])
            applied = bootstrap_database._apply_migrations(conn, migrations)

        self.assertEqual(applied, ["002_second.sql", "003_third.sql"])
        cursor = conn.cursor.return_value.__enter__.return_value
        executed = [args[0] for args, _ in cursor.execute.call_args_list]
        self.assertEqual(executed[0], "SELECT pg_advisory_xact_lock(%s)")
        self.assertIn("CREATE TABLE IF NOT EXISTS public.schema_migration", executed[1])
        self.assertIn("CREATE INDEX IF NOT EXISTS idx_b ON public.game (fk_season);", executed)
        self.assertIn("CREATE INDEX IF NOT EXISTS idx_c ON public.action (fk_player_game);", executed)
        self.assertFalse(any("idx_a" in sql for sql in executed))
        conn.commit.assert_called_once_with()

    def test_missing_migrations_dir_is_a_noop(self):
        conn = _fake_conn()
        applied = bootstrap_database._apply_migrations(conn, Path("/nonexistent/migrations/path"))

        self.assertEqual(applied, [])
        conn.cursor.assert_not_called()
        conn.commit.assert_not_called()

    def test_fk_index_migration_is_idempotent_and_complete(self):
        migration = (
            Path(__file__).resolve().parents[1]
            / "database"
            / "migrations"
            / "001_add_fk_indexes.sql"
        ).read_text(encoding="utf-8")

        for index_name in (
            "idx_game_season_start_time",
            "idx_player_game_game",
            "idx_player_game_player",
            "idx_action_player_game",
        ):
            self.assertIn(f"CREATE INDEX IF NOT EXISTS {index_name}", migration)

    def test_ensure_schema_loads_only_schema_sql_when_tables_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            schema = Path(tmp) / "schema.sql"
            schema.write_text("CREATE TABLE public.player (id int);\n\\echo ignored\n", encoding="utf-8")

            conn = _fake_conn()
            cursor = conn.cursor.return_value.__enter__.return_value
            cursor.fetchone.return_value = (False,)

            with patch.dict("os.environ", {"SCHEMA_SQL": str(schema)}):
                bootstrap_database._ensure_schema(conn)

        executed = [args[0] for args, _ in cursor.execute.call_args_list]
        self.assertTrue(any("CREATE TABLE public.player (id int);" in sql for sql in executed))
        self.assertFalse(any("\\echo" in sql for sql in executed))
        conn.commit.assert_called_once_with()

    def test_log_admin_state_allows_zero_admins_for_first_run_setup(self):
        conn = _fake_conn()
        cursor = conn.cursor.return_value.__enter__.return_value

        cursor.fetchone.return_value = (0,)
        self.assertFalse(bootstrap_database._log_admin_state(conn))

        cursor.fetchone.return_value = (1,)
        self.assertTrue(bootstrap_database._log_admin_state(conn))

    def test_main_runs_schema_migrations_achievements_and_admin_log_in_order(self):
        events: list[str] = []
        conn = MagicMock()
        with (
            patch.object(bootstrap_database, "_connect_with_retries", return_value=conn),
            patch.object(bootstrap_database, "_ensure_schema", side_effect=lambda _: events.append("schema")),
            patch.object(bootstrap_database, "_apply_migrations", side_effect=lambda _: events.append("migrate")),
            patch.object(bootstrap_database, "_sync_achievements", side_effect=lambda _: events.append("achievements")),
            patch.object(bootstrap_database, "_log_admin_state", side_effect=lambda _: events.append("admin")),
        ):
            exit_code = bootstrap_database.main()

        self.assertEqual(exit_code, 0)
        self.assertEqual(events, ["schema", "migrate", "achievements", "admin"])
        conn.close.assert_called_once_with()


def _fake_conn(already_applied: list[str] | None = None) -> MagicMock:
    conn = MagicMock()
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [(name,) for name in (already_applied or [])]
    return conn


if __name__ == "__main__":
    unittest.main()
