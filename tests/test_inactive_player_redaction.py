import unittest
from datetime import datetime

from app.modules.games.service import Service as GameService
from app.modules.players.service import Service as PlayerService


class InactivePlayerRedactionTests(unittest.TestCase):
    def test_game_summary_redacts_inactive_players_and_registrants(self):
        service = GameService.__new__(GameService)
        service.repository = _SummaryRepository()

        summary = service._build_game_summaries([10])[10]

        self.assertEqual(summary["registered_by"]["username"], "REDACTED")
        self.assertEqual(summary["red_team"][0]["username"], "REDACTED")
        self.assertEqual(summary["red_team"][0]["player_id"], 1)
        self.assertEqual(summary["blue_team"][0]["username"], "Bob")

    def test_attached_registrants_are_redacted_when_inactive(self):
        summaries = {10: {"game_id": 10, "registered_by": None}}
        service = GameService.__new__(GameService)

        service._attach_game_registrants(
            summaries_by_game_id=summaries,
            registrants_by_game_id={
                10: {"id": 4, "username": "Dana", "is_active": False, "is_competitive": True}
            },
        )

        self.assertEqual(summaries[10]["registered_by"]["username"], "REDACTED")
        self.assertEqual(summaries[10]["registered_by"]["id"], 4)

    def test_game_timeline_redacts_inactive_actor_and_position_snapshot(self):
        service = GameService.__new__(GameService)
        service.repository = _TimelineRepository()

        detail = service.get_game_timeline(10)

        self.assertEqual(detail["red_team"][0]["username"], "REDACTED")
        self.assertEqual(detail["blue_team"][0]["username"], "Bob")
        self.assertEqual(detail["timeline"][0]["player_username"], "REDACTED")
        self.assertEqual(detail["timeline"][0]["positions"]["red"]["attack"]["username"], "REDACTED")

    def test_player_profile_redacts_inactive_teammates_and_opponents(self):
        profile = PlayerService._build_player_profile(
            player_meta={"id": 99, "username": "Viewer", "is_competitive": True, "is_admin": False},
            rank_row=None,
            profile_rows=[
                _profile_row(opponent_id=2, opponent_username="Bob", opponent_is_active=True),
                _profile_row(opponent_id=3, opponent_username="Carol", opponent_is_active=False),
            ],
        )

        game = profile["games"][0]
        self.assertEqual(game["teammate"]["username"], "REDACTED")
        opponents = {opponent["id"]: opponent["username"] for opponent in game["opponents"]}
        self.assertEqual(opponents[2], "Bob")
        self.assertEqual(opponents[3], "REDACTED")
        self.assertEqual(profile["partners"]["most_played"]["player"]["username"], "REDACTED")


class _SummaryRepository:
    def list_game_summary_player_rows(self, game_ids):
        return [
            {
                "game_id": 10,
                "start_time": datetime(2026, 5, 1, 20, 0),
                "game_type": "standard",
                "red_final_score": 10,
                "blue_final_score": 8,
                "duration": 600,
                "registered_by_player_id": 4,
                "registered_by_username": "Dana",
                "registered_by_is_active": False,
                "registered_by_is_competitive": True,
                "player_id": 1,
                "username": "Alice",
                "is_active": False,
                "is_competitive": True,
                "player_game_id": 101,
                "elo_score": 1012.0,
                "side": "red",
                "time_in_attack": 0.6,
                "initial_position": "attack",
            },
            {
                "game_id": 10,
                "start_time": datetime(2026, 5, 1, 20, 0),
                "game_type": "standard",
                "red_final_score": 10,
                "blue_final_score": 8,
                "duration": 600,
                "registered_by_player_id": 4,
                "registered_by_username": "Dana",
                "registered_by_is_active": False,
                "registered_by_is_competitive": True,
                "player_id": 2,
                "username": "Bob",
                "is_active": True,
                "is_competitive": True,
                "player_game_id": 102,
                "elo_score": 998.0,
                "side": "blue",
                "time_in_attack": 0.4,
                "initial_position": "attack",
            },
        ]

    def list_action_frequency_rows_by_game_ids(self, game_ids):
        return []

    def list_swap_action_rows_by_game_ids(self, game_ids):
        return []


class _TimelineRepository:
    def get_game_basic_info(self, game_id):
        return {
            "id": game_id,
            "start_time": datetime(2026, 5, 1, 20, 0),
            "game_type": "standard",
            "red_final_score": 10,
            "blue_final_score": 8,
            "duration": 600,
        }

    def get_players_by_game(self, game_id):
        return [
            {
                "player_id": 1,
                "username": "Alice",
                "is_active": False,
                "is_competitive": True,
                "player_game_id": 101,
                "elo_score": 1012.0,
                "side": "red",
                "time_in_attack": 0.6,
                "initial_position": "attack",
            },
            {
                "player_id": 2,
                "username": "Bob",
                "is_active": True,
                "is_competitive": True,
                "player_game_id": 102,
                "elo_score": 998.0,
                "side": "blue",
                "time_in_attack": 0.4,
                "initial_position": "attack",
            },
        ]

    def get_game_actions(self, game_id):
        return [
            {
                "offset_time": 12,
                "action_type": "goal",
                "player_id": 1,
                "username": "Alice",
                "is_active": False,
                "side": "red",
                "position": "attack",
            }
        ]


def _profile_row(opponent_id, opponent_username, opponent_is_active):
    return {
        "game_id": 10,
        "start_time": datetime(2026, 5, 1, 20, 0),
        "game_type": "standard",
        "duration_seconds": 600,
        "side": "red",
        "initial_position": "attack",
        "player_score": 10,
        "opponent_score": 8,
        "elo_score": 1012.0,
        "time_in_attack": 0.6,
        "teammate_id": 4,
        "teammate_username": "Dana",
        "teammate_is_active": False,
        "opponent_id": opponent_id,
        "opponent_username": opponent_username,
        "opponent_is_active": opponent_is_active,
    }


if __name__ == "__main__":
    unittest.main()
