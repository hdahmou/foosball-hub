import os
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import jwt
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.admin.router import router as admin_router
from app.core.config import get_settings
from app.modules.games.elo import LEAGUE_MIN_ELO
from app.modules.players.errors import CompetitiveCooldownError
from app.web_ui.router import router as web_router
from app.web_ui.security import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_token,
    parse_session_token,
)


COOKIE_SECRET = "cookie-test-key-" * 4
OTHER_SECRET = "0123456789abcdef" * 2


class SessionCookieSecretTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(web_router)
        app.include_router(admin_router)
        app.state.settings = SimpleNamespace(cookie_secret_key=COOKIE_SECRET)
        app.state.db_pool = Mock()
        self.client = self.enterContext(TestClient(app))
        self.repository = self.enterContext(patch("app.web_ui.security.PlayerRepository")).return_value
        self.repository.__enter__.return_value = self.repository
        self.repository.__exit__.side_effect = lambda *_: self.repository.close()
        self.user = {"id": 7, "username": "Alice", "is_competitive": False, "is_admin": False}
        self.repository.get_player_profile_meta.return_value = self.user

    def test_cookie_secret_token_is_accepted(self):
        token = create_session_token(7, COOKIE_SECRET)
        claims = jwt.decode(token, COOKIE_SECRET, algorithms=["HS256"], issuer="foosball-hub")

        self.assertEqual(set(claims), {"sub", "iat", "exp", "typ", "iss"})
        self.assertEqual(claims["sub"], "7")
        self.assertEqual(claims["typ"], "session")
        self.assertEqual(claims["exp"] - claims["iat"], 30 * 24 * 60 * 60)
        self.assertEqual(parse_session_token(token, COOKIE_SECRET), 7)

    def test_invalid_cookies_are_cleared_without_player_lookup(self):
        token = create_session_token(7, COOKIE_SECRET)
        claims = jwt.decode(token, COOKIE_SECRET, algorithms=["HS256"])
        invalid_tokens = {
            "empty": "",
            "malformed": "not-a-session-token",
            "tampered": token + "x",
            "wrong secret": create_session_token(7, OTHER_SECRET),
            "wrong algorithm": jwt.encode(claims, COOKIE_SECRET, algorithm="HS512"),
        }
        for name, value in invalid_tokens.items():
            with self.subTest(name=name):
                response = self.client.get("/web/me", headers={"cookie": f"{SESSION_COOKIE_NAME}={value}"})
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.json()["authenticated"])
                self.assertIn("Max-Age=0", response.headers["set-cookie"])
        self.repository.get_player_profile_meta.assert_not_called()

    def test_invalid_session_claims_are_rejected(self):
        token = create_session_token(7, COOKIE_SECRET)
        claims = jwt.decode(token, COOKIE_SECRET, algorithms=["HS256"])
        for changes in (
            {"iat": 1, "exp": 2},
            {"typ": "reset"},
            {"iss": "other-app"},
            {"sub": "not-an-id"},
            {"sub": 7},
            {"sub": "0"},
            {"sub": "-1"},
        ):
            with self.subTest(changes=changes):
                invalid = jwt.encode({**claims, **changes}, COOKIE_SECRET, algorithm="HS256")
                self.assertIsNone(parse_session_token(invalid, COOKIE_SECRET))

        for key in ("exp", "sub", "iat", "typ", "iss"):
            with self.subTest(missing=key):
                incomplete = claims.copy()
                del incomplete[key]
                invalid = jwt.encode(incomplete, COOKIE_SECRET, algorithm="HS256")
                self.assertIsNone(parse_session_token(invalid, COOKIE_SECRET))

    def test_missing_cookie_stays_anonymous_without_clear(self):
        response = self.client.get("/web/me")

        self.assertEqual(response.json(), {"authenticated": False, "user": None, "league_min_elo": LEAGUE_MIN_ELO, "competitive": {}})
        self.assertNotIn("set-cookie", response.headers)
        self.repository.get_player_profile_meta.assert_not_called()

    def test_optional_user_uses_live_player_profile(self):
        self.client.cookies.set(SESSION_COOKIE_NAME, create_session_token(7, COOKIE_SECRET))
        with patch("app.web_ui.router.PlayerService.get_competitive_available_at", return_value=None) as cooldown:
            response = self.client.get("/web/me")

        cooldown.assert_called_once_with(7)
        expected = {
            **self.user,
            "rank": None,
            "ranked_player_count": 0,
            "competitive_available_at": None,
            "competitive_cooldown_days": 7,
        }
        self.assertEqual(response.json(), {"authenticated": True, "user": expected, "league_min_elo": LEAGUE_MIN_ELO, "competitive": {}})
        self.assertNotIn("set-cookie", response.headers)
        self.repository.get_player_profile_meta.assert_called_once_with(7)
        self.repository.close.assert_called_once_with()

    def test_deactivated_user_cookie_is_cleared(self):
        self.repository.get_player_profile_meta.return_value = None
        self.client.cookies.set(SESSION_COOKIE_NAME, create_session_token(7, COOKIE_SECRET))
        response = self.client.get("/web/me")

        self.assertFalse(response.json()["authenticated"])
        self.assertIn("Max-Age=0", response.headers["set-cookie"])
        self.repository.close.assert_called_once_with()

    def test_invalid_cookie_is_cleared_on_auth_error_response(self):
        self.client.cookies.set(SESSION_COOKIE_NAME, "invalid")
        response = self.client.get("/web/private/dashboard", headers={"x-forwarded-proto": "https, http"})

        self.assertEqual(response.status_code, 401)
        self.assertIn(f"{SESSION_COOKIE_NAME}=", response.headers["set-cookie"])
        self.assertIn("Max-Age=0", response.headers["set-cookie"])
        self.assertIn("Secure", response.headers["set-cookie"])

    def test_non_admin_is_forbidden_after_one_player_lookup(self):
        self.client.cookies.set(SESSION_COOKIE_NAME, create_session_token(7, COOKIE_SECRET))
        response = self.client.get("/admin/api/bootstrap")

        self.assertEqual(response.status_code, 403)
        self.assertNotIn("set-cookie", response.headers)
        self.repository.get_player_profile_meta.assert_called_once_with(7)
        self.repository.close.assert_called_once_with()

    def test_login_and_logout_use_consistent_cookie_attributes(self):
        self.enterContext(patch("app.web_ui.router.PlayerService.login", return_value=self.user))
        self.enterContext(patch("app.web_ui.router.log_server_event"))
        for scheme, forwarded, secure in (("http", "http", False), ("https", "http", True), ("http", "https", True)):
            with self.subTest(scheme=scheme, forwarded=forwarded):
                base = f"{scheme}://testserver/web"
                headers = {"x-forwarded-proto": forwarded}
                login = self.client.post(f"{base}/login", headers=headers, json={"username": "Alice", "password": "pw"})
                logout = self.client.post(f"{base}/logout", headers=headers)

                self.assertEqual(parse_session_token(login.cookies[SESSION_COOKIE_NAME], COOKIE_SECRET), 7)
                for response, age in ((login, SESSION_MAX_AGE_SECONDS), (logout, 0)):
                    cookie = response.headers["set-cookie"]
                    self.assertIn(f"Max-Age={age}", cookie)
                    self.assertIn("HttpOnly", cookie)
                    self.assertIn("SameSite=lax", cookie)
                    self.assertEqual("Secure" in cookie, secure)

    def test_competitive_update_does_not_reissue_cookie(self):
        self.client.cookies.set(SESSION_COOKIE_NAME, create_session_token(7, COOKIE_SECRET))
        available_at = datetime(2027, 1, 2, 15, 30, tzinfo=UTC)
        with (
            patch("app.web_ui.router.PlayerService.update_competitive_status", return_value=available_at),
            patch("app.web_ui.presenters.PlayerService.get_player_current_elo", return_value=1100),
            patch("app.web_ui.presenters.PlayerService.get_players", return_value=[{**self.user, "is_competitive": True}]),
            patch(
                "app.web_ui.presenters.PlayerService.get_player_rank_summary",
                return_value={"rank": 4, "ranked_player_count": 13},
            ),
        ):
            response = self.client.put("/web/account/competitive", json={"is_competitive": True})

        self.assertEqual(response.status_code, 200)
        account = response.json()["me"]["user"]
        self.assertTrue(account["is_competitive"])
        self.assertEqual(account["rank"], 4)
        self.assertEqual(response.json()["me"]["competitive"], {account["username"]: True})
        self.assertEqual(account["ranked_player_count"], 13)
        self.assertEqual(datetime.fromisoformat(account["competitive_available_at"]), available_at)
        self.assertEqual(account["competitive_cooldown_days"], 7)
        self.assertNotIn("set-cookie", response.headers)

    def test_competitive_cooldown_returns_retry_after_rounded_up(self):
        self.client.cookies.set(SESSION_COOKIE_NAME, create_session_token(7, COOKIE_SECRET))
        now = datetime(2027, 1, 2, 15, 30, tzinfo=UTC)
        available_at = now + timedelta(seconds=60, milliseconds=20)
        with (
            patch("app.web_ui.router.datetime") as clock,
            patch("app.web_ui.router.PlayerService.update_competitive_status",
                  side_effect=CompetitiveCooldownError(available_at)),
        ):
            clock.now.return_value = now
            response = self.client.put("/web/account/competitive", json={"is_competitive": True})

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "61")
        self.assertIn("2027-01-02", response.json()["detail"])
        self.assertNotIn("set-cookie", response.headers)


class CookieSecretSettingsTests(unittest.TestCase):
    def test_get_settings_succeeds_without_origin_allowlist(self):
        with patch.dict(os.environ, _required_env(), clear=True):
            settings = get_settings()

        self.assertEqual(settings.cookie_secret_key, COOKIE_SECRET)

    def test_missing_cookie_secret_key_fails_configuration(self):
        env = _required_env()
        del env["COOKIE_SECRET_KEY"]

        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "COOKIE_SECRET_KEY"):
                get_settings()

    def test_empty_cookie_secret_key_fails_configuration(self):
        env = _required_env()
        env["COOKIE_SECRET_KEY"] = " "

        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "COOKIE_SECRET_KEY"):
                get_settings()

    def test_short_cookie_secret_key_fails_configuration(self):
        env = _required_env()
        env["COOKIE_SECRET_KEY"] = "x" * 31

        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "32 bytes"):
                get_settings()

    def test_exact_32_byte_cookie_secret_key_is_accepted(self):
        env = _required_env()
        env["COOKIE_SECRET_KEY"] = "x" * 32

        with patch.dict(os.environ, env, clear=True):
            settings = get_settings()

        self.assertEqual(settings.cookie_secret_key, "x" * 32)

    def test_missing_contact_email_fails_configuration(self):
        env = _required_env()
        del env["CONTACT_EMAIL"]

        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "CONTACT_EMAIL"):
                get_settings()


def _required_env():
    return {
        "DB_NAME": "foosball",
        "DB_USER": "foosball",
        "DB_PASSWORD": "password",
        "DB_HOST": "localhost",
        "DB_PORT": "5432",
        "COOKIE_SECRET_KEY": COOKIE_SECRET,
        "ADMIN_TOKEN": "admin-token",
        "CONTACT_EMAIL": "admin@example.test",
    }


if __name__ == "__main__":
    unittest.main()
