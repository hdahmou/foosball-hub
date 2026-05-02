import unittest

from app.modules.players.auth import BCRYPT_MAX_PASSWORD_BYTES, hash_password, verify_password
from app.modules.players.errors import AuthenticationError, ValidationError
from app.modules.players.service import Service


class PasswordAuthTests(unittest.TestCase):
    def test_verify_password_returns_false_for_password_over_bcrypt_limit(self):
        password_hash = hash_password("valid-password")
        long_password = "x" * (BCRYPT_MAX_PASSWORD_BYTES + 1)

        self.assertFalse(verify_password(long_password, password_hash))

    def test_verify_password_counts_utf8_bytes_not_characters(self):
        password_hash = hash_password("valid-password")
        long_password = "é" * 37

        self.assertFalse(verify_password(long_password, password_hash))

    def test_hash_password_rejects_password_over_bcrypt_limit(self):
        long_password = "x" * (BCRYPT_MAX_PASSWORD_BYTES + 1)

        with self.assertRaisesRegex(ValueError, "72 bytes"):
            hash_password(long_password)

    def test_login_with_password_over_bcrypt_limit_is_authentication_failure(self):
        service = Service.__new__(Service)
        service.repository = _CredentialsRepository()

        with self.assertRaises(AuthenticationError):
            service.login("alice", "x" * (BCRYPT_MAX_PASSWORD_BYTES + 1))

    def test_new_password_over_bcrypt_limit_is_validation_failure(self):
        service = Service.__new__(Service)

        with self.assertRaisesRegex(ValidationError, "72 bytes"):
            service._validate_new_password("x" * (BCRYPT_MAX_PASSWORD_BYTES + 1))


class _CredentialsRepository:
    def get_player_credentials(self, username):
        return {
            "id": 1,
            "username": username,
            "is_competitive": True,
            "password_hash": hash_password("valid-password"),
        }


if __name__ == "__main__":
    unittest.main()
