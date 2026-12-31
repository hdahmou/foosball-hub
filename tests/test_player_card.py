import unittest
from contextlib import nullcontext
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from app.modules.achievements.service import Service as AchievementService
from app.modules.players.errors import NotFoundError
from app.modules.players.service import Service as PlayerService
from app.web_ui.loaders import load_player_card_payload


LAST_GAME = datetime(2026, 12, 22, 11, 20, tzinfo=UTC)


class PlayerCardTests(unittest.TestCase):
    def test_card_says_who_and_when_but_not_who_is_competitive(self):
        repository = MagicMock()
        repository.get_player_profile_meta.return_value = {"id": 8, "username": "Bob", "is_competitive": True}
        repository.get_season_for_date.return_value = {"id": 3}
        repository.get_last_game_at.return_value = LAST_GAME
        with (
            patch("app.web_ui.loaders.db_connection", return_value=nullcontext(MagicMock())),
            patch("app.modules.players.service.Repository", return_value=repository),
            patch.object(AchievementService, "get_unlocked", return_value=[]) as unlocked,
        ):
            card = load_player_card_payload(MagicMock(), 8, season_id=None)
        unlocked.assert_called_once_with(8, 3)
        self.assertEqual(
            card,
            {
                "player": {"id": 8, "username": "Bob"},
                "season_id": 3,
                "last_game_at": LAST_GAME,
                "achievements": [],
            },
        )

    def test_unknown_or_inactive_player_has_no_card(self):
        service = PlayerService(conn=MagicMock())
        service.repository = MagicMock()
        service.repository.get_player_profile_meta.return_value = None
        with self.assertRaises(NotFoundError):
            service.get_player_card(99)

    def test_only_unlocked_achievements_in_catalog_order(self):
        service = AchievementService(conn=MagicMock())
        service.repository = MagicMock()
        service.repository.list_stored_achievements.return_value = {8: {"blitz": {}, "first_win": {}}}
        self.assertEqual(
            service.get_unlocked(8, 3),
            [
                {"key": "first_win", "title": "First Win", "icon": "first_win"},
                {"key": "blitz", "title": "Blitz", "icon": "blitz"},
            ],
        )


if __name__ == "__main__":
    unittest.main()
