import unittest

from app.modules.players.auth import (
    BCRYPT_MAX_PASSWORD_BYTES,
    generate_reset_password,
    hash_password,
    verify_password,
)
from app.modules.players.errors import AuthenticationError, NotFoundError, ValidationError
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

    def test_reset_password_generates_unique_random_verifiable_passwords(self):
        service = Service.__new__(Service)
        repository = _ResetRepository()
        service.repository = repository

        first = service.reset_password(player_id=7)
        first_hash = repository.saved_hash
        second = service.reset_password(player_id=7)
        second_hash = repository.saved_hash

        self.assertEqual(first["username"], "Alice")
        self.assertNotEqual(first["qr_code_content"], second["qr_code_content"])
        self.assertTrue(verify_password(first["qr_code_content"], first_hash))
        self.assertTrue(verify_password(second["qr_code_content"], second_hash))
        self.assertFalse(verify_password(first["qr_code_content"], second_hash))
        self.assertEqual(repository.commits, 2)

    def test_reset_password_raises_not_found_for_unknown_player(self):
        service = Service.__new__(Service)
        service.repository = _ResetRepository(username=None)

        with self.assertRaises(NotFoundError):
            service.reset_password(player_id=999)

    def test_generate_reset_password_fits_bcrypt_limit(self):
        generated = generate_reset_password()

        self.assertGreaterEqual(len(generated), 20)
        self.assertLessEqual(len(generated.encode("utf-8")), BCRYPT_MAX_PASSWORD_BYTES)


class _CredentialsRepository:
    def get_player_credentials(self, username):
        return {
            "id": 1,
            "username": username,
            "is_competitive": True,
            "password_hash": hash_password("valid-password"),
        }


class _ResetRepository:
    def __init__(self, username="Alice"):
        self.username = username
        self.saved_hash = None
        self.commits = 0

    def get_username_by_id(self, player_id):
        return self.username

    def update_password_hash(self, player_id, password_hash):
        self.saved_hash = password_hash
        return True

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


if __name__ == "__main__":
    unittest.main()
