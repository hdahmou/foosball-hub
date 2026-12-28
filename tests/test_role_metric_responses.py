import unittest
from datetime import datetime, timedelta

from app.modules.players.service import Service as PlayerService
from app.web_ui.analytics import build_player_contributions


class RoleMetricResponseTests(unittest.TestCase):
    def test_profile_separates_total_record_from_role_performance(self):
        rows = []
        start = datetime(2026, 5, 1, 12, 0)
        for index in range(16):
            attack_game = index < 4
            rows.append(
                _profile_row(
                    game_id=index + 1,
                    start_time=start + timedelta(days=index),
                    initial_position="attack" if attack_game else "defense",
                    player_score=10 if index < 14 else 8,
                    opponent_score=8 if index < 14 else 10,
                    historical_time_in_attack=0.0 if attack_game else 1.0,
                )
            )

        profile = PlayerService._build_player_profile(
            player_meta={"id": 99, "username": "Viewer", "is_competitive": True, "is_admin": False},
            rank=None,
            starting_elo=1045,
            profile_rows=rows,
            swap_rows=[],
        )

        self.assertEqual(profile["record"], {"wins": 14, "losses": 2})
        self.assertEqual(profile["ranking"]["elo_history"], [1045] + [row["elo_score"] for row in rows])
        self.assertEqual(profile["ranking"]["elo"], rows[-1]["elo_score"])
        self.assertNotIn("mean_slider", profile["metrics"])
        self.assertNotIn("best_position", profile["metrics"])
        self.assertNotIn("position_summary", profile["metrics"])

        performance = profile["metrics"]["role_performance"]
        self.assertEqual(
            performance["best_role"],
            {"role": "attack", "games": 4, "wins": 4, "losses": 0, "win_rate": 1.0},
        )
        defense = next(row for row in performance["by_role"] if row["role"] == "defense")
        self.assertEqual(defense["games"], 12)
        self.assertEqual(defense["wins"], 10)
        self.assertEqual(defense["losses"], 2)

    def test_contributions_use_role_usage_and_ignore_stored_time_in_attack(self):
        games = [
            _game(
                role_usage={
                    "attack_share": 0.3,
                    "defense_share": 0.7,
                    "attack_seconds": 30,
                    "defense_seconds": 70,
                }
            ),
            _game(
                role_usage={
                    "attack_share": 0.6,
                    "defense_share": 0.4,
                    "attack_seconds": 60,
                    "defense_seconds": 40,
                }
            ),
        ]

        rows = build_player_contributions(games)
        alice = next(row for row in rows if row["player_id"] == 1)

        self.assertNotIn("attack_share", alice)
        self.assertAlmostEqual(alice["role_usage"]["attack_share"], 0.45)
        self.assertEqual(alice["role_usage"]["attack_seconds"], 90.0)
        self.assertEqual(alice["role_usage"]["defense_seconds"], 110.0)


def _profile_row(
    *,
    game_id,
    start_time,
    initial_position,
    player_score,
    opponent_score,
    historical_time_in_attack,
):
    return {
        "game_id": game_id,
        "start_time": start_time,
        "game_type": "standard",
        "duration_seconds": 60,
        "side": "red",
        "initial_position": initial_position,
        "player_score": player_score,
        "opponent_score": opponent_score,
        "elo_score": 1000.0 + game_id,
        "time_in_attack": historical_time_in_attack,
        "teammate_id": 4,
        "teammate_username": "Dana",
        "teammate_is_active": True,
        "opponent_id": 5,
        "opponent_username": "Bob",
        "opponent_is_active": True,
    }


def _game(*, role_usage):
    return {
        "red_score": 10,
        "blue_score": 8,
        "red_team": [
            {
                "player_id": 1,
                "username": "Alice",
                "role_usage": role_usage,
                "time_in_attack": 1.0,
            }
        ],
        "blue_team": [],
    }


if __name__ == "__main__":
    unittest.main()
