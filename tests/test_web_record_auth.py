import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.web_ui.router import router
from app.web_ui.security import require_web_user


class WebRecordAuthTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        app.state.settings = SimpleNamespace(
            cookie_secret_key="test-key" * 4,
            contact_email="admin@example.com",
        )
        app.state.db_pool = Mock()
        app.state.action_catalog = object()
        self.client = self.enterContext(TestClient(app))
        self.game = {
            "game_type": "free",
            "duration_seconds": 60,
            "teams": {"red": {"attack": 1, "defense": 2}, "blue": {"attack": 3, "defense": 4}},
            "actions": [
                {"type": "goal", "side": "red", "position": "attack", "offset_seconds": second}
                for second in range(1, 11)
            ],
        }

    def test_balance_and_standard_game_require_login(self):
        for path, body in (
            ("/web/balance", {"player_ids": [1, 2, 3, 4]}),
            ("/web/games/standard", self.game),
        ):
            with self.subTest(path=path):
                response = self.client.post(path, json=body)
                self.assertEqual(response.status_code, 401)
                self.assertNotIn("set-cookie", response.headers)

    def test_standard_game_registers_signed_in_player(self):
        self.client.app.dependency_overrides[require_web_user] = lambda: {"id": 42}
        with patch("app.web_ui.router.GameService.add_game", return_value=123) as add_game:
            response = self.client.post("/web/games/standard", json=self.game)

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["game_id"], 123)
        add_game.assert_called_once_with(payload["encoded_message"], registered_by_player_id=42)

    def test_anonymous_record_bootstrap_hides_players(self):
        with patch("app.web_ui.router.SeasonService.list_seasons", return_value=[]):
            response = self.client.get("/web/record/bootstrap")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["players"], [])
        self.assertEqual(payload["contact_email"], "admin@example.com")


if __name__ == "__main__":
    unittest.main()
