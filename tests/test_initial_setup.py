import unittest
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.modules.players.auth import verify_password
from app.modules.players.errors import (
    AuthenticationError,
    DuplicateUsernameError,
    SetupAlreadyCompletedError,
    ValidationError,
)
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.errors import NoSeasonError
from app.web_ui.loaders import load_home_payload
from app.web_ui.router import router as web_router
from app.web_ui.security import SESSION_COOKIE_NAME


def _test_settings() -> Settings:
    return Settings(
        dbname="foosball",
        dbuser="foosball",
        dbpassword="dev",
        dbhost="localhost",
        dbport="5432",
        cookie_secret_key="0" * 32,
        admin_token="secret-setup-token",
        contact_email="admin@example.com",
    )


class _FakePool:
    def __init__(self) -> None:
        self.conn = MagicMock()

    def getconn(self):
        return self.conn

    def putconn(self, conn) -> None:
        pass


class InitialSetupServiceTests(unittest.TestCase):
    def _make_service(self, *, active_admins: int = 0, existing_user_id: int | None = None):
        service = PlayerService.__new__(PlayerService)
        repo = MagicMock()
        repo.count_active_admins.return_value = active_admins
        repo.get_player_id_by_username.return_value = existing_user_id
        repo.create_player.return_value = 7
        service.repository = repo
        return service, repo

    def test_create_initial_admin_locks_hashes_and_commits(self):
        service, repo = self._make_service(active_admins=0)

        user = service.create_initial_admin(username="  Alice  ", password="strong-password")

        repo.acquire_setup_lock.assert_called_once_with()
        repo.count_active_admins.assert_called_once_with()
        repo.create_player.assert_called_once()
        kwargs = repo.create_player.call_args.kwargs
        self.assertEqual(kwargs["username"], "Alice")
        self.assertFalse(kwargs["is_competitive"])
        self.assertTrue(kwargs["is_admin"])
        self.assertTrue(verify_password("strong-password", kwargs["password_hash"]))
        repo.commit.assert_called_once_with()
        self.assertEqual(
            user,
            {"id": 7, "username": "Alice", "is_competitive": False, "is_admin": True},
        )

    def test_create_initial_admin_rejects_when_admin_already_exists(self):
        service, repo = self._make_service(active_admins=1)

        with self.assertRaises(SetupAlreadyCompletedError):
            service.create_initial_admin(username="Alice", password="strong-password", authorized=False)

        repo.acquire_setup_lock.assert_called_once_with()
        repo.create_player.assert_not_called()
        repo.rollback.assert_called_once_with()

    def test_create_initial_admin_rejects_unauthorized_when_setup_pending(self):
        service, repo = self._make_service(active_admins=0)

        with self.assertRaises(AuthenticationError):
            service.create_initial_admin(username="Alice", password="strong-password", authorized=False)

        repo.acquire_setup_lock.assert_called_once_with()
        repo.create_player.assert_not_called()
        repo.rollback.assert_called_once_with()

    def test_create_initial_admin_rejects_blank_username_and_duplicate(self):
        service, repo = self._make_service(active_admins=0)
        with self.assertRaises(ValidationError):
            service.create_initial_admin(username="   ", password="strong-password")
        repo.acquire_setup_lock.assert_not_called()

        service, repo = self._make_service(active_admins=0, existing_user_id=3)
        with self.assertRaises(DuplicateUsernameError):
            service.create_initial_admin(username="Alice", password="strong-password")
        repo.rollback.assert_called_once_with()


class InitialSetupRouterTests(unittest.TestCase):
    def _make_client(self) -> TestClient:
        app = FastAPI()
        app.state.settings = _test_settings()
        app.state.db_pool = _FakePool()
        app.include_router(web_router)
        return TestClient(app)

    def test_home_payload_reports_needs_setup_based_on_active_admin_presence(self):
        pool = _FakePool()
        fake_seasons = MagicMock()
        fake_seasons.__enter__.return_value = fake_seasons
        fake_seasons.list_seasons.return_value = []

        fake_players = MagicMock()
        fake_players.__enter__.return_value = fake_players

        fake_games = MagicMock()
        fake_games.__enter__.return_value = fake_games
        fake_games.get_all_games_summary.side_effect = NoSeasonError("No season")

        with (
            patch("app.web_ui.loaders.SeasonService", return_value=fake_seasons),
            patch("app.web_ui.loaders.PlayerService", return_value=fake_players),
            patch("app.web_ui.loaders.GameService", return_value=fake_games),
        ):
            fake_players.has_active_admin.return_value = False
            pending = load_home_payload(pool, None, contact_email="admin@example.com")
            self.assertTrue(pending["needs_setup"])
            self.assertFalse(pending["me"]["authenticated"])

            fake_players.has_active_admin.return_value = True
            ready = load_home_payload(pool, None, contact_email="admin@example.com")
            self.assertFalse(ready["needs_setup"])

    def test_setup_succeeds_with_valid_token_and_sets_session_cookie(self):
        client = self._make_client()
        fake_players = MagicMock()
        fake_players.__enter__.return_value = fake_players
        fake_players.has_active_admin.return_value = False
        fake_players.create_initial_admin.return_value = {
            "id": 1,
            "username": "Admin",
            "is_competitive": False,
            "is_admin": True,
        }

        with (
            patch("app.web_ui.router.PlayerService", return_value=fake_players),
            patch("app.web_ui.router.log_server_event") as log_event,
        ):
            res = client.post(
                "/web/setup",
                json={
                    "admin_token": "secret-setup-token",
                    "username": "Admin",
                    "password": "password123",
                },
            )

        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertTrue(body["authenticated"])
        self.assertEqual(body["user"]["username"], "Admin")
        self.assertTrue(body["user"]["is_admin"])
        self.assertIn(SESSION_COOKIE_NAME, res.cookies)
        log_event.assert_called_once()
        self.assertEqual(log_event.call_args.kwargs["name"], "audit.initial_setup_complete")

    def test_setup_rejects_wrong_token_when_setup_pending(self):
        client = self._make_client()
        fake_players = MagicMock()
        fake_players.__enter__.return_value = fake_players
        fake_players.create_initial_admin.side_effect = AuthenticationError("Invalid admin token")

        with patch("app.web_ui.router.PlayerService", return_value=fake_players):
            res = client.post(
                "/web/setup",
                json={
                    "admin_token": "wrong-token",
                    "username": "Admin",
                    "password": "password123",
                },
            )

        self.assertEqual(res.status_code, 403)
        self.assertFalse(fake_players.create_initial_admin.call_args.kwargs["authorized"])

    def test_setup_returns_conflict_after_completion_even_with_wrong_token(self):
        client = self._make_client()
        fake_players = MagicMock()
        fake_players.__enter__.return_value = fake_players
        fake_players.create_initial_admin.side_effect = SetupAlreadyCompletedError(
            "Initial setup has already been completed"
        )

        with patch("app.web_ui.router.PlayerService", return_value=fake_players):
            res = client.post(
                "/web/setup",
                json={
                    "admin_token": "wrong-token",
                    "username": "Admin",
                    "password": "password123",
                },
            )

        self.assertEqual(res.status_code, 409)
        self.assertFalse(fake_players.create_initial_admin.call_args.kwargs["authorized"])

    def test_setup_rejects_short_password(self):
        client = self._make_client()
        res = client.post(
            "/web/setup",
            json={
                "admin_token": "secret-setup-token",
                "username": "Admin",
                "password": "123",
            },
        )
        self.assertEqual(res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
