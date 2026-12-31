import unittest
from datetime import datetime, timedelta

from app.modules.games.role_metrics import build_role_performance
from app.modules.players.service import Service as PlayerService
from app.web_ui.analytics import build_player_contributions


class RoleMetricResponseTests(unittest.TestCase):
    def test_profile_separates_total_record_from_role_performance(self):
        rows = []
        start = datetime(2026, 5, 1, 12, 0)
        for index in range(16):
            attack_game = index < 5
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
        self.assertEqual(performance["min_games_required"], 5)
        attack, defense = performance["by_role"]
        self.assertEqual(attack, {"role": "attack", "games": 5.0, "win_rate": 1.0})
        self.assertEqual((defense["role"], defense["games"]), ("defense", 11.0))
        self.assertAlmostEqual(defense["win_rate"], 9 / 11)

    def test_a_game_counts_for_each_role_by_the_time_spent_in_it(self):
        attack, defense = build_role_performance(
            [
                _played("win", attack=45, defense=55),
                _played("loss", attack=100, defense=0),
                _played("win", attack=0, defense=300),
            ]
            * 4
        )

        self.assertEqual((attack["games"], defense["games"]), (5.8, 6.2))
        self.assertAlmostEqual(attack["win_rate"], 0.45 / 1.45)
        self.assertAlmostEqual(defense["win_rate"], 1.0)
        # Every game counts once, so together the roles hold exactly the games won.
        self.assertAlmostEqual(attack["win_rate"] * 5.8 + defense["win_rate"] * 6.2, 8)

    def test_a_long_game_weighs_no_more_than_a_short_one(self):
        attack, defense = build_role_performance(
            [_played("win", attack=600, defense=600), _played("loss", attack=60, defense=60)] * 5
        )

        self.assertEqual((attack["games"], defense["games"]), (5.0, 5.0))
        self.assertEqual((attack["win_rate"], defense["win_rate"]), (0.5, 0.5))

    def test_less_than_five_games_in_a_role_give_no_win_rate(self):
        attack, defense = build_role_performance([_played("win", attack=4996, defense=5004)] * 10)

        self.assertEqual(attack, {"role": "attack", "games": 4.996, "win_rate": None})
        self.assertEqual(defense, {"role": "defense", "games": 5.004, "win_rate": 1.0})

    def test_parts_that_add_up_to_five_games_are_enough(self):
        parts = [
            _played("win", attack=10, defense=90),
            _played("win", attack=20, defense=80),
            _played("loss", attack=70, defense=30),
        ]

        self.assertAlmostEqual(build_role_performance(parts * 5)[0]["win_rate"], 0.3)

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


def _played(result, *, attack, defense):
    total = attack + defense
    return {
        "result": result,
        "role_usage": {"attack_share": attack / total, "defense_share": defense / total},
    }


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
