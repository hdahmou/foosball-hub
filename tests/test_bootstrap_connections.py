import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psycopg2
from psycopg2.pool import ThreadedConnectionPool

from app.admin.router import AdminPlayerRoleRequest, update_player_admin_role
from app.modules.games.service import Service as GameService
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.errors import NoSeasonError
from app.modules.seasons.service import Service as SeasonService
from app.web_ui.loaders import load_player_profile_payload
from app.web_ui.router import home_bootstrap, private_dashboard, record_bootstrap


class BootstrapConnectionTests(unittest.TestCase):
    def setUp(self):
        self.pool = Mock(spec=ThreadedConnectionPool)
        self.user = {
            "id": 7,
            "username": "Alice",
            "is_competitive": True,
            "is_admin": True,
        }
        self.seasons = self.enterContext(patch.object(SeasonService, "list_seasons", return_value=[]))
        self.seasons_stats = self.enterContext(
            patch.object(SeasonService, "list_seasons_with_stats", return_value=[])
        )
        self.enterContext(patch.object(PlayerService, "get_players", return_value=[self.user]))
        self.enterContext(
            patch.object(PlayerService, "get_players_with_activity", return_value=[self.user])
        )
        self.enterContext(patch.object(PlayerService, "get_players_elo", return_value=[]))
        self.enterContext(patch.object(PlayerService, "get_starting_elos", return_value={7: 1195.0}))
        self.elo = self.enterContext(patch.object(PlayerService, "get_player_current_elo", return_value=1000.0))
        self.games = self.enterContext(patch.object(GameService, "get_all_games_summary", return_value=[]))

    def assert_one_checkout(self):
        self.pool.getconn.assert_called_once_with()
        self.pool.putconn.assert_called_once_with(self.pool.getconn.return_value)

    def test_home_includes_inherited_rating_on_the_shared_connection(self):
        self.elo.return_value = 1195
        payload = home_bootstrap(
            user=self.user,
            db_pool=self.pool,
            settings=SimpleNamespace(contact_email="admin@example.test"),
            action_catalog=None,
        )

        self.assert_one_checkout()
        self.assertEqual(payload["me"]["user"]["current_elo"], 1195)
        self.assertEqual(payload["public_stats"]["metrics"]["player_count"], 0)
        self.assertEqual(payload["home"]["personal"]["current_elo"], 1195.0)
        self.assertIsNone(payload["home"]["personal"]["rank"])

    def test_only_competitive_players_see_who_is_competitive(self):
        other = {"id": 8, "username": "Bob", "is_competitive": False}
        with patch.object(PlayerService, "get_players", return_value=[self.user, other]):
            seen = record_bootstrap(user=self.user, db_pool=self.pool)["me"]["competitive"]
            hidden = record_bootstrap(user={**self.user, "is_competitive": False}, db_pool=self.pool)["me"]["competitive"]

        self.assertEqual(seen, {"Alice": True, "Bob": False})
        self.assertEqual(hidden, {})

    def test_record_bootstrap_rolls_back_failed_rating_lookup_and_continues(self):
        self.elo.side_effect = psycopg2.Error("rating lookup failed")
        self.games.return_value = [{"red_team": [self.user]}]
        with self.assertLogs("app.web_ui.presenters", level="ERROR"):
            payload = record_bootstrap(user=self.user, db_pool=self.pool)

        self.assert_one_checkout()
        self.pool.getconn.return_value.rollback.assert_called_once_with()
        self.assertNotIn("current_elo", payload["me"]["user"])
        self.assertEqual(payload["players"][0]["games_played"], 1)

    @patch("app.web_ui.presenters.utc_today", return_value=date(2026, 5, 1))
    def test_season_labels_include_both_boundary_days(self, _today):
        self.seasons.return_value = [
            {"id": 3, "start_date": date(2026, 5, 2), "end_date": None},
            {"id": 2, "start_date": date(2026, 5, 1), "end_date": date(2026, 5, 1)},
            {"id": 1, "start_date": date(2026, 4, 1), "end_date": date(2026, 4, 30)},
        ]
        payload = record_bootstrap(user=self.user, db_pool=self.pool)
        self.assertEqual([s["status"] for s in payload["seasons"]], ["scheduled", "current", "closed"])

    def test_bootstrap_before_first_season_keeps_session_without_ratings_or_games(self):
        self.seasons.return_value = [{"id": 1, "start_date": date.max, "end_date": None}]
        self.elo.side_effect = NoSeasonError()
        self.games.side_effect = NoSeasonError()
        with self.assertNoLogs("app.web_ui.presenters", level="ERROR"):
            payload = record_bootstrap(user=self.user, db_pool=self.pool)

        self.assertTrue(payload["me"]["authenticated"])
        self.assertNotIn("current_elo", payload["me"]["user"])
        self.assertEqual(payload["seasons"][0]["status"], "scheduled")
        self.assertEqual(payload["players"][0]["games_played"], 0)

    def test_dashboard_returns_connection_when_last_service_fails(self):
        self.games.side_effect = RuntimeError("game lookup failed")
        with patch.object(PlayerService, "get_players_elo", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "game lookup failed"):
                private_dashboard(request=Mock(), user=self.user, season_id=None, db_pool=self.pool)

        self.assert_one_checkout()

    def test_admin_write_reuses_connection_for_bootstrap_and_rating(self):
        with patch.object(PlayerService, "update_admin_status"):
            result = update_player_admin_role(
                player_id=8,
                data=AdminPlayerRoleRequest(is_admin=True),
                user=self.user,
                db_pool=self.pool,
            )

        self.assert_one_checkout()
        self.assertEqual(result["bootstrap"]["me"]["user"]["current_elo"], 1000.0)

    def test_only_competitive_players_open_each_others_pages(self):
        def opens(viewer_competitive, target_competitive, target=8):
            profile = {"player": {"id": target, "is_competitive": target_competitive}, "games": []}
            with (
                patch.object(PlayerService, "get_player_profile", return_value=profile),
                patch.object(GameService, "get_scoring_actions_by_game_ids", return_value={}),
            ):
                try:
                    user = {**self.user, "is_competitive": viewer_competitive}
                    load_player_profile_payload(self.pool, target, user=user, season_id=None, action_catalog=None)
                except PermissionError:
                    return False
            return True

        self.assertTrue(opens(True, True))
        self.assertFalse(opens(True, False))
        self.assertFalse(opens(False, True))
        self.assertFalse(opens(False, False))
        self.assertTrue(opens(False, False, target=7), "your own page always opens")


if __name__ == "__main__":
    unittest.main()
