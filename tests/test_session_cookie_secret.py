import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException, Response

from app.core.config import get_settings
from app.web_ui.security import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    _b64encode,
    _sign,
    create_session_token,
    optional_web_user,
    parse_session_token,
    require_admin_user,
    require_web_user,
)


COOKIE_SECRET = "cookie-secret"
APP_SECRET = "0123456789abcdef"


class SessionCookieSecretTests(unittest.TestCase):
    def test_cookie_secret_token_is_accepted(self):
        token = create_session_token(_user(), COOKIE_SECRET)

        result = parse_session_token(token, COOKIE_SECRET)

        self.assertFalse(result.should_clear_cookie)
        self.assertEqual(result.user["id"], 7)
        self.assertEqual(result.user["username"], "Alice")

    def test_app_client_secret_token_is_rejected(self):
        token = create_session_token(_user(), APP_SECRET)

        result = parse_session_token(token, COOKIE_SECRET)

        self.assertTrue(result.should_clear_cookie)
        self.assertIsNone(result.user)

    def test_changing_cookie_secret_invalidates_existing_cookie(self):
        token = create_session_token(_user(), "old-cookie-secret")

        result = parse_session_token(token, COOKIE_SECRET)

        self.assertTrue(result.should_clear_cookie)
        self.assertIsNone(result.user)

    def test_missing_cookie_stays_anonymous_without_clear(self):
        result = parse_session_token(None, COOKIE_SECRET)

        self.assertFalse(result.should_clear_cookie)
        self.assertIsNone(result.user)

    def test_malformed_cookie_is_cleared(self):
        result = parse_session_token("not-a-session-token", COOKIE_SECRET)

        self.assertTrue(result.should_clear_cookie)
        self.assertIsNone(result.user)

    def test_tampered_cookie_is_cleared(self):
        token = create_session_token(_user(), COOKIE_SECRET)

        result = parse_session_token(f"{token}x", COOKIE_SECRET)

        self.assertTrue(result.should_clear_cookie)
        self.assertIsNone(result.user)

    def test_expired_cookie_is_cleared(self):
        with patch("app.web_ui.security.time.time", return_value=1_000):
            token = create_session_token(_user(), COOKIE_SECRET)

        with patch("app.web_ui.security.time.time", return_value=1_000 + SESSION_MAX_AGE_SECONDS + 1):
            result = parse_session_token(token, COOKIE_SECRET)

        self.assertTrue(result.should_clear_cookie)
        self.assertIsNone(result.user)

    def test_invalid_payload_cookie_is_cleared(self):
        token = _signed_payload({"exp": 4_000_000_000}, COOKIE_SECRET)

        result = parse_session_token(token, COOKIE_SECRET)

        self.assertTrue(result.should_clear_cookie)
        self.assertIsNone(result.user)

    def test_optional_user_clears_invalid_cookie(self):
        request = SimpleNamespace(cookies={SESSION_COOKIE_NAME: "not-a-session-token"}, state=SimpleNamespace())
        response = Response()
        settings = SimpleNamespace(cookie_secret_key=COOKIE_SECRET)

        user = optional_web_user(request=request, response=response, settings=settings, db_pool=object())

        self.assertIsNone(user)
        self.assertTrue(request.state.clear_session_cookie)
        self.assertIn("foosball_session=", response.headers["set-cookie"])

    def test_optional_user_leaves_missing_cookie_alone(self):
        request = SimpleNamespace(cookies={}, state=SimpleNamespace())
        response = Response()
        settings = SimpleNamespace(cookie_secret_key=COOKIE_SECRET)

        user = optional_web_user(request=request, response=response, settings=settings, db_pool=object())

        self.assertIsNone(user)
        self.assertFalse(hasattr(request.state, "clear_session_cookie"))
        self.assertNotIn("set-cookie", response.headers)

    def test_optional_user_accepts_valid_cookie(self):
        token = create_session_token(_user(), COOKIE_SECRET)
        request = SimpleNamespace(cookies={SESSION_COOKIE_NAME: token}, state=SimpleNamespace())
        response = Response()
        settings = SimpleNamespace(cookie_secret_key=COOKIE_SECRET)

        with patch("app.web_ui.security.PlayerRepository", return_value=_PlayerRepository()):
            user = optional_web_user(request=request, response=response, settings=settings, db_pool=object())

        self.assertEqual(user["id"], 7)
        self.assertEqual(user["username"], "Alice")
        self.assertFalse(hasattr(request.state, "clear_session_cookie"))
        self.assertNotIn("set-cookie", response.headers)

    def test_marked_cookie_is_cleared_on_auth_error_response(self):
        request = SimpleNamespace(state=SimpleNamespace(clear_session_cookie=True))

        with self.assertRaises(HTTPException) as context:
            require_web_user(request=request, user=None)

        self.assertEqual(context.exception.status_code, 401)
        self.assertIn("foosball_session=", context.exception.headers["Set-Cookie"])

    def test_admin_recheck_missing_user_clears_cookie(self):
        request = SimpleNamespace(state=SimpleNamespace())

        with patch("app.web_ui.security.PlayerRepository", return_value=_MissingPlayerRepository()):
            with self.assertRaises(HTTPException) as context:
                require_admin_user(request=request, user=_user(), db_pool=object())

        self.assertEqual(context.exception.status_code, 401)
        self.assertIn("foosball_session=", context.exception.headers["Set-Cookie"])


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

    def test_cookie_secret_key_must_differ_from_app_client_secret_key(self):
        env = _required_env()
        env["COOKIE_SECRET_KEY"] = env["APP_CLIENT_SECRET_KEY"]

        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "different"):
                get_settings()

    def test_missing_contact_email_fails_configuration(self):
        env = _required_env()
        del env["CONTACT_EMAIL"]

        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "CONTACT_EMAIL"):
                get_settings()


class _PlayerRepository:
    def get_player_profile_meta(self, player_id):
        self.player_id = player_id
        return {
            "id": player_id,
            "username": "Alice",
            "is_competitive": True,
            "is_admin": False,
        }

    def close(self):
        pass


class _MissingPlayerRepository:
    def get_player_profile_meta(self, player_id):
        self.player_id = player_id
        return None

    def close(self):
        pass


def _user():
    return {
        "id": 7,
        "username": "Alice",
        "is_competitive": True,
        "is_admin": False,
    }


def _signed_payload(payload, secret):
    payload_b64 = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    return f"{payload_b64}.{_sign(payload_b64, secret)}"


def _required_env():
    return {
        "DB_NAME": "foosball",
        "DB_USER": "foosball",
        "DB_PASSWORD": "password",
        "DB_HOST": "localhost",
        "DB_PORT": "5432",
        "APP_CLIENT_SECRET_KEY": APP_SECRET,
        "COOKIE_SECRET_KEY": COOKIE_SECRET,
        "ADMIN_TOKEN": "admin-token",
        "CONTACT_EMAIL": "admin@example.test",
    }


if __name__ == "__main__":
    unittest.main()
