import unittest

from app.web_ui.router import _build_public_stats


class WebPublicStatsTests(unittest.TestCase):
    def test_public_stats_includes_48_half_hour_game_distribution(self):
        stats = _build_public_stats([
            _game("2026-05-01T09:15:00", 10, 8),
            _game("2026-05-01T09:45:00", 8, 10),
            _game("2026-05-01T21:05:00", 10, 7),
        ])

        distribution = stats["charts"]["hourly_distribution"]

        self.assertEqual(len(distribution), 48)
        self.assertEqual(distribution[18], {"slot": 18, "hour": 9, "minute": 0, "games": 1})
        self.assertEqual(distribution[19], {"slot": 19, "hour": 9, "minute": 30, "games": 1})
        self.assertEqual(distribution[42], {"slot": 42, "hour": 21, "minute": 0, "games": 1})
        self.assertEqual(distribution[6], {"slot": 6, "hour": 3, "minute": 0, "games": 0})

    def test_public_stats_omits_empty_hourly_distribution_without_games(self):
        stats = _build_public_stats([])

        self.assertEqual(stats["charts"]["hourly_distribution"], [])


def _game(date, red_score, blue_score):
    return {
        "date": date,
        "game_type": "free",
        "red_score": red_score,
        "blue_score": blue_score,
        "duration_seconds": 300,
        "red_team": [],
        "blue_team": [],
    }


if __name__ == "__main__":
    unittest.main()
