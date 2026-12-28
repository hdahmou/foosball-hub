import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import call, patch

from app.modules.games.errors import NotFoundError
from app.modules.games.repository import Repository
from app.modules.games.service import Service


class GameDeleteTests(unittest.TestCase):
    def test_repository_deletes_actions_before_game(self):
        repository = Repository.__new__(Repository)
        cursor = _RecordingCursor()
        repository.cursor = lambda: cursor

        repository.delete_game(75)

        statements = [_compact_sql(statement) for statement, _ in cursor.calls]
        self.assertEqual(len(statements), 2)
        self.assertTrue(statements[0].startswith("DELETE FROM action"))
        self.assertIn("FROM player_game", statements[0])
        self.assertEqual(statements[1], "DELETE FROM game WHERE id = %s")
        self.assertEqual(cursor.calls[0][1], (75,))
        self.assertEqual(cursor.calls[1][1], (75,))
        self.assertTrue(cursor.closed)

    def test_service_locks_before_lookup_and_unlinks_messages_before_deleting_game(self):
        service = Service.__new__(Service)
        repository = _FakeDeleteRepository()
        service.repository = repository

        with patch("app.modules.games.service.build_updated_elo_scores", return_value={303: 1012.5}):
            service.delete_game(75)

        self.assertEqual(
            repository.events,
            [
                ("lock",),
                ("get_context", 75),
                ("unlink_messages", 75),
                ("delete_game", 75),
                ("update_elo", {303: 1012.5}),
                ("commit",),
            ],
        )

    def test_missing_game_rolls_back_locked_transaction(self):
        service = Service.__new__(Service)
        repository = _FakeDeleteRepository()
        repository.game_context = None
        service.repository = repository

        with self.assertRaises(NotFoundError):
            service.delete_game(75)

        self.assertEqual(repository.events, [("lock",), ("get_context", 75), ("rollback",)])

    def test_season_one_correction_stops_before_season_two(self):
        service = Service.__new__(Service)
        repository = service.repository = _FakeDeleteRepository()
        repository.game_context["fk_season"] = 1
        with patch("app.modules.games.service.recalculate_full_season") as replay:
            service.delete_game(75)
        replay.assert_not_called()
        self.assertEqual(repository.events[-1], ("commit",))

    def test_deleting_last_game_still_replays_later_seasons_in_order(self):
        service = Service.__new__(Service)
        repository = service.repository = _FakeDeleteRepository()
        repository.game_context["fk_season"] = 2
        with patch("app.modules.games.service.recalculate_full_season") as replay:
            service.delete_game(75)
        self.assertEqual(replay.call_args_list, [call(repository, 3), call(repository, 4)])
        self.assertEqual(repository.events[-2:], [("update_elo", {}), ("commit",)])

    def test_failed_later_replay_rolls_back_the_whole_deletion(self):
        service = Service.__new__(Service)
        repository = service.repository = _FakeDeleteRepository()
        repository.game_context["fk_season"] = 2
        with patch("app.modules.games.service.recalculate_full_season", side_effect=[None, RuntimeError("failed")]):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                service.delete_game(75)
        self.assertEqual(repository.events[-1], ("rollback",))
        self.assertNotIn(("commit",), repository.events)

    def test_schema_cascades_action_delete_from_player_game(self):
        schema = (Path(__file__).resolve().parents[1] / "database" / "sql_db_creation.sql").read_text()

        self.assertIn(
            "constraint action_fk_player_game_fkey foreign KEY (fk_player_game) references player_game (id) on update CASCADE on delete CASCADE",
            schema,
        )


class _RecordingCursor:
    def __init__(self):
        self.calls = []
        self.closed = False

    def execute(self, statement, params=None):
        self.calls.append((statement, params))

    def close(self):
        self.closed = True


class _FakeDeleteRepository:
    def __init__(self):
        self.events = []
        self.game_context = {"fk_season": 4, "start_time": datetime(2026, 5, 1, 12, 0)}

    def list_seasons(self):
        return [{"id": season_id} for season_id in (4, 3, 2, 1)]

    def list_elo_history_rows(self, from_datetime, season_id):
        return []

    def acquire_advisory_lock(self):
        self.events.append(("lock",))

    def get_game_context(self, game_id):
        self.events.append(("get_context", game_id))
        return self.game_context

    def unlink_messages_for_game(self, game_id):
        self.events.append(("unlink_messages", game_id))

    def delete_game(self, game_id):
        self.events.append(("delete_game", game_id))

    def update_player_game_elo_scores(self, rows):
        self.events.append(("update_elo", rows))

    def commit(self):
        self.events.append(("commit",))

    def rollback(self):
        self.events.append(("rollback",))


def _compact_sql(statement):
    return " ".join(statement.split())


if __name__ == "__main__":
    unittest.main()
