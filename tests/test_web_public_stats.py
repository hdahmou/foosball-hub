import unittest

from app.web_ui.analytics import build_public_stats


class WebPublicStatsTests(unittest.TestCase):
    def test_public_stats_includes_96_quarter_hour_time_of_day_distribution(self):
        stats = build_public_stats([
            _game("2026-05-01T13:17:00", 10, 8),
            _game("2026-05-01T16:15:00", 8, 10),
            _game("2026-05-01T16:29:00", 10, 7),
        ])

        distribution = stats["charts"]["time_of_day"]
        busiest = stats["charts"]["busiest_slot"]

        self.assertEqual(len(distribution), 96)
        self.assertEqual(
            distribution[53],
            {"slot": 53, "hour": 13, "minute": 15, "label": "13:15", "games": 1},
        )
        self.assertEqual(
            distribution[65],
            {"slot": 65, "hour": 16, "minute": 15, "label": "16:15", "games": 2},
        )
        self.assertEqual(
            distribution[12],
            {"slot": 12, "hour": 3, "minute": 0, "label": "03:00", "games": 0},
        )
        self.assertEqual(busiest, {"slot": 65, "hour": 16, "minute": 15, "label": "16:15", "games": 2})

    def test_public_stats_counts_hours_in_the_viewers_time_zone(self):
        games = [_game("2026-05-01T13:17:00", 10, 8), _game("2026-12-01T13:17:00", 10, 8)]

        def busiest(time_zone):
            stats = build_public_stats(games, time_zone=time_zone)
            return [slot["label"] for slot in stats["charts"]["time_of_day"] if slot["games"]]

        self.assertEqual(busiest("Europe/Paris"), ["14:15", "15:15"])
        self.assertEqual(busiest("Not/AZone"), ["13:15"])
        self.assertEqual(busiest(None), ["13:15"])

    def test_public_stats_omits_empty_time_of_day_without_games(self):
        stats = build_public_stats([])

        self.assertEqual(stats["charts"]["time_of_day"], [])
        self.assertIsNone(stats["charts"]["busiest_slot"])
        self.assertEqual(stats["metrics"]["player_count"], 0)
        self.assertIsNone(stats["last_game_replay"])

    def test_public_stats_counts_distinct_season_players(self):
        games = [
            _game("2026-05-01T10:00:00", 10, 9, red=[1, 2], blue=[3, 4]),
            _game("2026-05-01T09:30:00", 5, 5, red=[1, 3], blue=[2, 5]),
            _game("2026-05-01T09:00:00", 10, 4, red=[1, 2], blue=[3, 4]),
        ]

        stats = build_public_stats(games)

        self.assertEqual(stats["metrics"]["games_tracked"], 3)
        self.assertEqual(stats["metrics"]["player_count"], 5)
        self.assertEqual(stats["recent_games"][1]["winner"], "draw")


    def test_public_stats_adds_up_the_time_played(self):
        games = [
            _game("2026-05-01T10:00:00", 10, 9, seconds=605),
            _game("2026-05-01T09:30:00", 10, 5, seconds=3361),
            _game("2026-05-01T09:00:00", 10, 4, seconds=None),
        ]

        metrics = build_public_stats(games)["metrics"]
        self.assertEqual(metrics["total_duration_seconds"], 3966)

        empty = build_public_stats([])["metrics"]
        self.assertEqual((empty["total_duration_seconds"], empty["total_goals"]), (0, 0))

    def test_public_stats_counts_every_kind_of_goal(self):
        game = _game("2026-05-01T10:00:00", 10, 9, red=[1, 2], blue=[3, 4])
        game["red_team"][0]["action_frequencies"] = {
            "goal": {"attack": 6, "defense": 1},
            "gamelle": {"attack": 1, "defense": 0},
        }
        game["blue_team"][1]["action_frequencies"] = {
            "goal": {"attack": 0, "defense": 9},
            "suicide_goal": {"attack": 0, "defense": 2},
        }

        self.assertEqual(build_public_stats([game, game])["metrics"]["total_goals"], 38)


def _game(date, red_score, blue_score, *, red=(), blue=(), seconds=300):
    return {
        "date": date,
        "game_type": "free",
        "red_score": red_score,
        "blue_score": blue_score,
        "duration_seconds": seconds,
        "red_team": [{"id": pid} for pid in red],
        "blue_team": [{"id": pid} for pid in blue],
    }


if __name__ == "__main__":
    unittest.main()
