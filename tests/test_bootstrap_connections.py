import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psycopg2
from psycopg2.pool import ThreadedConnectionPool

from app.admin.router import AdminPlayerRoleRequest, update_player_admin_role
from app.modules.games.service import Service as GameService
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.service import Service as SeasonService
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
        self.enterContext(patch.object(SeasonService, "list_seasons", return_value=[]))
        self.enterContext(patch.object(PlayerService, "get_players", return_value=[self.user]))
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
        )

        self.assert_one_checkout()
        self.assertEqual(payload["me"]["user"]["current_elo"], 1195)
        self.assertEqual(payload["public_stats"]["metrics"]["player_count"], 1)

    def test_record_bootstrap_rolls_back_failed_rating_lookup_and_continues(self):
        self.elo.side_effect = psycopg2.Error("rating lookup failed")
        self.games.return_value = [{"red_team": [self.user]}]
        with self.assertLogs("app.web_ui.presenters", level="ERROR"):
            payload = record_bootstrap(user=self.user, db_pool=self.pool)

        self.assert_one_checkout()
        self.pool.getconn.return_value.rollback.assert_called_once_with()
        self.assertNotIn("current_elo", payload["me"]["user"])
        self.assertEqual(payload["players"][0]["games_played"], 1)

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


if __name__ == "__main__":
    unittest.main()
