import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import Mock, patch

from app.modules.games.action_catalog import ActionCatalog, ActionType
from app.modules.games.errors import InvalidMessageError
from app.modules.games.service import Service
from app.modules.seasons.errors import NoSeasonError
from app.web_ui.schemas import LiveActionRequest, LiveGameRequest


class GameRegistrantTests(unittest.TestCase):
    def setUp(self):
        self.today = self.enterContext(patch("app.modules.games.service.utc_today", return_value=date(2026, 5, 1)))
        self.service = Service.__new__(Service)
        self.service.repository = self.repository = _FakeRepository()
        self.service.action_catalog = _test_catalog()

    def test_schema_has_nullable_game_registrant_foreign_key(self):
        schema = (Path(__file__).resolve().parents[1] / "database" / "sql_db_creation.sql").read_text()

        self.assertIn("fk_registered_by_player integer null", schema)
        self.assertIn("foreign KEY (fk_registered_by_player) references player (id) on delete set null", schema)

    def test_service_passes_registered_player_to_game_insert(self):
        game_id = self.service.add_game(_live_game_request().encode(), registered_by_player_id=42)

        self.assertEqual(game_id, 99)
        self.assertEqual(self.repository.inserted_registered_by_player_id, 42)
        self.assertEqual(self.repository.events, ["lock", "insert_message", "update_elo", "commit"])

    def test_backdated_game_uses_submission_day_to_resolve_season(self):
        request = _live_game_request()
        request.started_at = datetime(2026, 1, 1)
        self.service.add_game(request.encode())

        self.repository.get_season_for_date.assert_called_once_with(date(2026, 5, 1))
        self.assertEqual(self.repository.inserted_season_id, 5)
        self.assertEqual(self.repository.inserted_game_date, datetime(2026, 1, 1, tzinfo=UTC))
        self.today.assert_called_once()

    def test_rollover_rejects_previous_day_and_accepts_midnight_utc(self):
        self.today.return_value = date(2026, 5, 2)
        self.repository.get_season_for_date.return_value = {
            "id": 6, "start_date": date(2026, 5, 2), "end_date": None,
        }
        request = _live_game_request()
        request.started_at = datetime.fromisoformat("2026-05-02T01:58:00+02:00")
        with self.assertRaises(InvalidMessageError):
            self.service.add_game(request.encode())
        self.assertEqual(self.repository.events, ["lock", "insert_message", "rollback"])

        request.started_at = datetime.fromisoformat("2026-05-02T02:00:00+02:00")
        self.service.add_game(request.encode())
        self.assertEqual(self.repository.inserted_season_id, 6)
        self.assertEqual(self.repository.inserted_game_date, datetime(2026, 5, 2, tzinfo=UTC))

    def test_future_day_rejected_with_or_without_a_scheduled_season(self):
        request = _live_game_request()
        request.started_at = datetime(2026, 5, 2)
        for end_date in (None, date(2026, 5, 1), date(2026, 5, 7)):
            with self.subTest(end_date=end_date):
                self.repository.get_season_for_date.return_value["end_date"] = end_date
                self.repository.events.clear()
                with self.assertRaises(InvalidMessageError):
                    self.service.add_game(request.encode())
                self.assertEqual(self.repository.events, ["lock", "insert_message", "rollback"])

    def test_rejects_game_when_no_season_covers_submission_day(self):
        self.repository.get_season_for_date.return_value = None
        with self.assertRaises(NoSeasonError):
            self.service.add_game(_live_game_request().encode())
        self.assertEqual(self.repository.events, ["lock", "insert_message", "rollback"])

    def test_invalid_game_rolls_back_locked_transaction(self):
        with patch("app.modules.games.service.parse_game_string", return_value={"game_actions": []}):
            with self.assertRaises(InvalidMessageError):
                self.service.add_game("encoded")

        self.assertEqual(self.repository.events, ["lock", "insert_message", "rollback"])

    def test_service_scores_with_injected_action_catalog(self):
        parsed_game = _parsed_game()
        parsed_game["game_actions"] = [
            {"name": "gamelle_lob", "side": "red", "position": "attack", "offset_time": 1},
            *[
                {"name": "goal", "side": "red", "position": "attack", "offset_time": second}
                for second in range(2, 11)
            ],
        ]

        with patch("app.modules.games.service.parse_game_string", return_value=parsed_game):
            self.service.add_game("encoded")

        self.assertEqual(self.repository.inserted_red_score, 10)
        self.assertEqual(self.repository.inserted_blue_score, -2)

    def test_service_accepts_encoded_game_without_registrant(self):
        game_id = self.service.add_game(_live_game_request().encode())

        self.assertEqual(game_id, 99)
        self.assertIsNone(self.repository.inserted_registered_by_player_id)
        self.assertEqual(self.repository.inserted_season_id, 5)

    def test_rejects_game_with_inactive_or_unknown_player(self):
        self.repository.active_player_ids = {1, 2, 3}
        with self.assertRaisesRegex(InvalidMessageError, "All four players must be active.*4"):
            self.service.add_game(_live_game_request().encode())
        self.assertEqual(self.repository.events, ["lock", "insert_message", "rollback"])


def _parsed_game():
    return {
        "game_date": datetime(2026, 5, 1, 20, 15, tzinfo=UTC),
        "game_type": 0,
        "game_duration": 30,
        "game_actions": [
            {"name": "goal", "side": "red", "position": "attack", "offset_time": second}
            for second in range(1, 11)
        ],
        "players_initial_position": [
            {"id": 1, "side": "red", "position": "attack"},
            {"id": 2, "side": "red", "position": "defense"},
            {"id": 3, "side": "blue", "position": "attack"},
            {"id": 4, "side": "blue", "position": "defense"},
        ],
    }


def _live_game_request():
    return LiveGameRequest(
        red_attack_id=1,
        red_defense_id=2,
        blue_attack_id=3,
        blue_defense_id=4,
        game_type=0,
        started_at=datetime(2026, 5, 1, 20, 15),
        duration_seconds=30,
        actions=[
            LiveActionRequest(name="goal", side="red", position="attack", offset_time=second)
            for second in range(1, 11)
        ],
    )


class _FakeRepository:
    def __init__(self):
        self.events = []
        self.get_season_for_date = Mock(return_value={
            "id": 5, "start_date": date(2026, 1, 1), "end_date": date(2026, 5, 1),
        })
        self.inserted_registered_by_player_id = None
        self.inserted_red_score = None
        self.inserted_blue_score = None
        self.active_player_ids = None

    def get_active_player_ids(self, player_ids):
        if self.active_player_ids is None:
            return set(player_ids)
        return set(player_ids) & set(self.active_player_ids)

    def acquire_advisory_lock(self):
        self.events.append("lock")

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def insert_user_message(self, message):
        self.events.append("insert_message")
        return 7

    def list_elo_history_rows(self, from_datetime, season_id):
        return []

    def insert_player_game_entries(self, game_id, players_initial_position):
        return {1: 11, 2: 12, 3: 13, 4: 14}

    def insert_actions(self, actions):
        pass

    def update_player_game_position_times(self, rows):
        pass

    def link_user_message_to_game(self, message_id, game_id):
        pass

    def update_player_game_elo_scores(self, rows):
        self.events.append("update_elo")

    def insert_game_entry(self, **kwargs):
        self.inserted_season_id = kwargs["season_id"]
        self.inserted_game_date = kwargs["game_date"]
        self.inserted_registered_by_player_id = kwargs["registered_by_player_id"]
        self.inserted_red_score = kwargs["red_score"]
        self.inserted_blue_score = kwargs["blue_score"]
        return 99


def _test_catalog():
    return ActionCatalog(
        [
            ActionType(id=1, name="goal", actor_impact=1, other_impact=0),
            ActionType(id=2, name="gamelle_lob", actor_impact=1, other_impact=-2),
            ActionType(id=3, name="swap_players", actor_impact=0, other_impact=0),
        ]
    )


if __name__ == "__main__":
    unittest.main()
