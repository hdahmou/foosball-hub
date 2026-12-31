import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from app.modules.achievements.catalog import (
    ACHIEVEMENT_CATALOG,
    PlayerSeasonGame,
    evaluate_player_season,
)
from app.modules.achievements.service import Service as AchievementService


BASE_TIME = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)


def _game(
    game_id: int,
    *,
    won: bool = True,
    game_type: str = "free",
    duration_seconds: int = 300,
    gamelle_count: int = 0,
    offset_hours: int | None = None,
) -> PlayerSeasonGame:
    hours = game_id if offset_hours is None else offset_hours
    return PlayerSeasonGame(
        game_id=game_id,
        start_time=BASE_TIME + timedelta(hours=hours),
        game_type=game_type,
        duration_seconds=duration_seconds,
        won=won,
        gamelle_count=gamelle_count,
    )


class AchievementCatalogTests(unittest.TestCase):
    def test_first_win_and_100_wins_thresholds(self):
        games = [_game(1, won=False)] + [_game(i, won=True) for i in range(2, 102)]
        res = evaluate_player_season(games)

        self.assertTrue(res["first_win"].unlocked)
        self.assertEqual(res["first_win"].game_id, 2)
        self.assertIsNone(res["first_win"].target)

        self.assertTrue(res["wins_100"].unlocked)
        self.assertEqual(res["wins_100"].game_id, 101)
        self.assertEqual(res["wins_100"].progress, 100)
        self.assertEqual(res["wins_100"].target, 100)

        almost = evaluate_player_season(games[:-1])
        self.assertFalse(almost["wins_100"].unlocked)
        self.assertEqual(almost["wins_100"].progress, 99)

    def test_win_and_loss_streaks_reset_and_unlock_on_tenth_game(self):
        # 5 wins, 1 loss, 10 wins (games 7..16), 10 losses (games 17..26)
        games = (
            [_game(i, won=True) for i in range(1, 6)]
            + [_game(6, won=False)]
            + [_game(i, won=True) for i in range(7, 17)]
            + [_game(i, won=False) for i in range(17, 27)]
        )
        res = evaluate_player_season(games)

        self.assertTrue(res["win_streak_10"].unlocked)
        self.assertEqual(res["win_streak_10"].game_id, 16)
        self.assertEqual(res["win_streak_10"].progress, 10)

        self.assertTrue(res["loss_streak_10"].unlocked)
        self.assertEqual(res["loss_streak_10"].game_id, 26)
        self.assertEqual(res["loss_streak_10"].progress, 10)

        # Removing game 11 leaves 9 consecutive wins (7..10, 12..16), revoking the 10-win streak
        broken = evaluate_player_season([g for g in games if g.game_id != 11])
        self.assertFalse(broken["win_streak_10"].unlocked)
        self.assertEqual(broken["win_streak_10"].progress, 9)
        self.assertTrue(broken["loss_streak_10"].unlocked)

    def test_blitz_requires_strict_win_under_three_minutes_and_positive_duration(self):
        non_qualifying = [
            _game(1, won=True, game_type="free", duration_seconds=90),
            _game(2, won=False, game_type="strict", duration_seconds=90),
            _game(3, won=True, game_type="strict", duration_seconds=0),
            _game(4, won=True, game_type="strict", duration_seconds=180),
        ]
        self.assertFalse(evaluate_player_season(non_qualifying)["blitz"].unlocked)

        qualifying = non_qualifying + [
            _game(5, won=True, game_type="strict", duration_seconds=179),
        ]
        blitz = evaluate_player_season(qualifying)["blitz"]
        self.assertTrue(blitz.unlocked)
        self.assertEqual(blitz.game_id, 5)

    def test_gamelles_3_in_one_game_tracks_best_single_game_progress(self):
        games = [_game(1, gamelle_count=1), _game(2, gamelle_count=2)]
        res = evaluate_player_season(games)
        self.assertFalse(res["gamelles_3_game"].unlocked)
        self.assertEqual(res["gamelles_3_game"].progress, 2)
        self.assertEqual(res["gamelles_3_game"].target, 3)

        games.append(_game(3, won=False, gamelle_count=3))
        res = evaluate_player_season(games)
        self.assertTrue(res["gamelles_3_game"].unlocked)
        self.assertEqual(res["gamelles_3_game"].game_id, 3)
        self.assertEqual(res["gamelles_3_game"].progress, 3)

    def test_catalog_has_expected_six_achievements(self):
        self.assertEqual(
            [spec.key for spec in ACHIEVEMENT_CATALOG],
            [
                "first_win",
                "wins_100",
                "win_streak_10",
                "loss_streak_10",
                "blitz",
                "gamelles_3_game",
            ],
        )

    def test_titles_that_do_not_say_what_was_done_come_with_a_description(self):
        self.assertEqual(
            {spec.key for spec in ACHIEVEMENT_CATALOG if not spec.clear_title},
            {"win_streak_10", "loss_streak_10", "blitz", "gamelles_3_game"},
        )
        self.assertTrue(all(spec.description for spec in ACHIEVEMENT_CATALOG))

    def test_only_single_game_achievements_are_marked_one_game(self):
        self.assertEqual(
            {spec.key for spec in ACHIEVEMENT_CATALOG if spec.one_game},
            {"first_win", "blitz", "gamelles_3_game"},
        )


class AchievementSyncTests(unittest.TestCase):
    def _make_service(self, *, games_by_player, stored_by_player, usernames=None):
        service = AchievementService.__new__(AchievementService)
        repo = MagicMock()
        repo.list_player_season_games.return_value = games_by_player
        repo.list_stored_achievements.return_value = stored_by_player
        repo.get_usernames_by_ids.return_value = usernames or {1: "Alice"}
        service.repository = repo
        return service, repo

    def test_sync_inserts_new_unlock_and_returns_notification_payload(self):
        win = _game(50, won=True, game_type="strict", duration_seconds=120)
        service, repo = self._make_service(
            games_by_player={1: [win]},
            stored_by_player={1: {}},
        )

        unlocked = service.sync_season_for_players(season_id=3, player_ids=[1])

        self.assertEqual({item["key"] for item in unlocked}, {"first_win", "blitz"})
        self.assertTrue(all(item["username"] == "Alice" for item in unlocked))
        self.assertEqual(repo.insert_achievement.call_count, 2)
        repo.delete_achievements_by_ids.assert_not_called()

    def test_deleting_earlier_progression_game_shifts_fk_game_without_revoking(self):
        # Player had 11 wins (1..11), game 1 was deleted, remaining are 2..11 (still 10-win streak!)
        remaining = [_game(i, won=True) for i in range(2, 12)]
        service, repo = self._make_service(
            games_by_player={1: remaining},
            stored_by_player={
                1: {
                    "first_win": {"id": 10, "fk_game": 1, "unlocked_at": _game(1).start_time},
                    "win_streak_10": {"id": 11, "fk_game": 10, "unlocked_at": _game(10).start_time},
                }
            },
        )

        unlocked = service.sync_season_for_players(season_id=3, player_ids=[1])

        self.assertEqual(unlocked, [])
        repo.insert_achievement.assert_not_called()
        repo.delete_achievements_by_ids.assert_not_called()
        self.assertEqual(repo.update_achievement.call_count, 2)
        updates = {c.kwargs["row_id"]: c.kwargs["game_id"] for c in repo.update_achievement.call_args_list}
        self.assertEqual(updates, {10: 2, 11: 11})

    def test_deleting_qualifying_game_revokes_achievement(self):
        # Player now has 0 wins in the season (only game was deleted)
        service, repo = self._make_service(
            games_by_player={1: []},
            stored_by_player={
                1: {
                    "first_win": {"id": 10, "fk_game": 50, "unlocked_at": _game(50).start_time},
                    "blitz": {"id": 11, "fk_game": 50, "unlocked_at": _game(50).start_time},
                }
            },
        )

        unlocked = service.sync_season_for_players(season_id=3, player_ids=[1])

        self.assertEqual(unlocked, [])
        repo.delete_achievements_by_ids.assert_called_once_with([10, 11])

    def test_schema_and_migration_define_player_achievement_consistently(self):
        root = Path(__file__).resolve().parents[1]
        schema = (root / "database" / "sql_db_creation.sql").read_text(encoding="utf-8")
        migration = (
            root / "database" / "migrations" / "002_add_player_achievement.sql"
        ).read_text(encoding="utf-8")

        for text in (schema, migration):
            self.assertIn("player_achievement", text)
            self.assertIn("player_achievement_unique", text)
            self.assertIn("on delete set null", text.lower())
            self.assertIn("idx_player_achievement_player_season", text)


if __name__ == "__main__":
    unittest.main()
