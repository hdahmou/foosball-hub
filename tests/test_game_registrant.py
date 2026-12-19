import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from app.modules.games.action_catalog import ActionCatalog, ActionType
from app.modules.games.errors import InvalidMessageError
from app.modules.games.service import Service
from app.web_ui.schemas import LiveActionRequest, LiveGameRequest


class GameRegistrantTests(unittest.TestCase):
    def test_schema_has_nullable_game_registrant_foreign_key(self):
        schema = (Path(__file__).resolve().parents[1] / "database" / "sql_db_creation.sql").read_text()

        self.assertIn("fk_registered_by_player integer null", schema)
        self.assertIn("foreign KEY (fk_registered_by_player) references player (id) on delete set null", schema)

    def test_service_passes_registered_player_to_game_insert(self):
        service = Service.__new__(Service)
        repository = _FakeRepository()
        service.repository = repository
        service.action_catalog = _test_catalog()

        game_id = service.add_game(_live_game_request().encode(), registered_by_player_id=42)

        self.assertEqual(game_id, 99)
        self.assertEqual(repository.inserted_registered_by_player_id, 42)
        self.assertEqual(repository.events, ["lock", "insert_message", "update_elo", "commit"])

    def test_invalid_game_rolls_back_locked_transaction(self):
        service = Service.__new__(Service)
        service.repository = _FakeRepository()

        with patch("app.modules.games.service.parse_game_string", return_value={"game_actions": []}):
            with self.assertRaises(InvalidMessageError):
                service.add_game("encoded")

        self.assertEqual(service.repository.events, ["lock", "insert_message", "rollback"])

    def test_service_scores_with_injected_action_catalog(self):
        service = Service.__new__(Service)
        repository = _FakeRepository()
        service.repository = repository
        service.action_catalog = _test_catalog()

        parsed_game = _parsed_game()
        parsed_game["game_actions"] = [
            {"name": "gamelle_lob", "side": "red", "position": "attack", "offset_time": 1},
            *[
                {"name": "goal", "side": "red", "position": "attack", "offset_time": second}
                for second in range(2, 11)
            ],
        ]

        with patch("app.modules.games.service.parse_game_string", return_value=parsed_game):
            service.add_game("encoded")

        self.assertEqual(repository.inserted_red_score, 10)
        self.assertEqual(repository.inserted_blue_score, -2)

    def test_service_accepts_encoded_game_without_registrant(self):
        service = Service.__new__(Service)
        service.repository = _FakeRepository()
        service.action_catalog = _test_catalog()

        game_id = service.add_game(_live_game_request().encode())

        self.assertEqual(game_id, 99)
        self.assertIsNone(service.repository.inserted_registered_by_player_id)


def _parsed_game():
    return {
        "game_date": datetime(2026, 5, 1, 20, 15),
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
        self.inserted_registered_by_player_id = None
        self.inserted_red_score = None
        self.inserted_blue_score = None

    def acquire_advisory_lock(self):
        self.events.append("lock")

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def insert_user_message(self, message):
        self.events.append("insert_message")
        return 7

    def get_latest_season(self):
        return {"id": 5, "start_date": date(2026, 1, 1), "end_date": None}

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
