import unittest

from app.modules.games.service import Service
from app.web_ui.analytics import build_registration_leaderboard


class RegistrationLeaderboardTests(unittest.TestCase):
    def test_registration_leaderboard_counts_signed_in_registrants(self):
        rows = build_registration_leaderboard([
            {"registered_by": {"id": 2, "username": "Bob", "is_competitive": True}},
            {"registered_by": {"id": 1, "username": "Alice", "is_competitive": False}},
            {"registered_by": {"id": 2, "username": "Bob", "is_competitive": True}},
            {"registered_by": None},
            {},
        ])

        self.assertEqual(rows, [
            {"id": 2, "player_id": 2, "username": "Bob", "is_competitive": True, "games_registered": 2},
            {"id": 1, "player_id": 1, "username": "Alice", "is_competitive": False, "games_registered": 1},
        ])

    def test_game_service_attaches_live_registrants_to_summaries(self):
        service = Service.__new__(Service)
        summaries = {
            10: {"game_id": 10, "registered_by": None},
            11: {"game_id": 11},
        }

        service._attach_game_registrants(
            summaries_by_game_id=summaries,
            registrants_by_game_id={
                10: {"id": 2, "username": "Bob", "is_competitive": True},
                11: None,
            },
        )

        self.assertEqual(summaries[10]["registered_by"], {"id": 2, "username": "Bob", "is_competitive": True})
        self.assertIsNone(summaries[11]["registered_by"])


if __name__ == "__main__":
    unittest.main()
