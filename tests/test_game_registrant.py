import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from app.modules.games.service import Service
from app.web_ui.router import LiveActionRequest, LiveGameRequest, _create_encoded_live_game


class GameRegistrantTests(unittest.TestCase):
    def test_schema_has_nullable_game_registrant_foreign_key(self):
        schema = (Path(__file__).resolve().parents[1] / "database" / "sql_db_creation.sql").read_text()

        self.assertIn("fk_registered_by_player integer null", schema)
        self.assertIn("foreign KEY (fk_registered_by_player) references player (id) on delete set null", schema)

    def test_service_passes_registered_player_to_game_insert(self):
        service = Service.__new__(Service)
        repository = _FakeRepository()
        service.repository = repository

        with patch("app.modules.games.service.parse_game_string", return_value=_parsed_game()), \
             patch("app.modules.games.service.get_selected_season", return_value={"id": 5, "start_date": datetime(2026, 1, 1), "end_date": None}), \
             patch("app.modules.games.service.season_contains_datetime", return_value=True), \
             patch("app.modules.games.service.build_updated_elo_scores", return_value={}):
            game_id = service.add_game("encoded", registered_by_player_id=42)

        self.assertEqual(game_id, 99)
        self.assertEqual(repository.inserted_registered_by_player_id, 42)

    def test_web_game_helper_accepts_none_registrant(self):
        service = _FakeGameService()
        game = _live_game_request()

        result = _create_encoded_live_game(game=game, game_service=service)

        self.assertEqual(result["game_id"], 123)
        self.assertIsNone(service.registered_by_player_id)

    def test_web_game_helper_passes_signed_in_registrant(self):
        service = _FakeGameService()

        _create_encoded_live_game(game=_live_game_request(), game_service=service, registered_by_player_id=42)

        self.assertEqual(service.registered_by_player_id, 42)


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
        self.inserted_registered_by_player_id = None

    def acquire_advisory_lock(self): pass
    def release_advisory_lock(self): pass
    def commit(self): pass
    def rollback(self): pass
    def insert_user_message(self, message): return 7
    def load_action_types(self): return {"goal": {"id": 1, "actor_impact": 1, "other_impact": 0}}
    def insert_player_game_entries(self, game_id, players_initial_position): return {1: 11, 2: 12, 3: 13, 4: 14}
    def insert_actions(self, actions): pass
    def update_player_game_position_times(self, rows): pass
    def link_user_message_to_game(self, message_id, game_id): pass
    def update_player_game_elo_scores(self, rows): pass

    def insert_game_entry(self, **kwargs):
        self.inserted_registered_by_player_id = kwargs["registered_by_player_id"]
        return 99


class _FakeGameService:
    def add_game(self, message, registered_by_player_id=None):
        self.message = message
        self.registered_by_player_id = registered_by_player_id
        return 123


if __name__ == "__main__":
    unittest.main()
