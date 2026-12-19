import unittest
from unittest.mock import patch

from fastapi import HTTPException, Request, Response

from app.admin.router import delete_player
from app.modules.players.errors import NotFoundError, ValidationError
from app.modules.players.service import Service


class PlayerDeactivationTests(unittest.TestCase):
    def test_deactivates_normal_player(self):
        service = Service.__new__(Service)
        repository = _DeactivationRepository({"id": 7, "username": "Alice", "is_admin": False})
        service.repository = repository

        result = service.deactivate_player(7, actor_player_id=2)

        self.assertEqual(result["id"], 7)
        self.assertFalse(result["is_self"])
        self.assertEqual(repository.deactivated_player_id, 7)
        self.assertEqual(repository.commits, 1)
        self.assertEqual(repository.rollbacks, 0)

    def test_missing_or_inactive_player_raises_not_found(self):
        service = Service.__new__(Service)
        service.repository = _DeactivationRepository(None)

        with self.assertRaises(NotFoundError):
            service.deactivate_player(7, actor_player_id=2)

    def test_deleting_last_active_admin_is_blocked(self):
        service = Service.__new__(Service)
        repository = _DeactivationRepository(
            {"id": 7, "username": "Alice", "is_admin": True},
            active_admin_count=1,
        )
        service.repository = repository

        with self.assertRaisesRegex(ValidationError, "At least one admin"):
            service.deactivate_player(7, actor_player_id=2)

        self.assertIsNone(repository.deactivated_player_id)
        self.assertEqual(repository.rollbacks, 1)

    def test_self_delete_succeeds_when_another_admin_remains(self):
        service = Service.__new__(Service)
        repository = _DeactivationRepository(
            {"id": 7, "username": "Alice", "is_admin": True},
            active_admin_count=2,
        )
        service.repository = repository

        result = service.deactivate_player(7, actor_player_id=7)

        self.assertTrue(result["is_self"])
        self.assertEqual(repository.deactivated_player_id, 7)
        self.assertEqual(repository.commits, 1)


class AdminPlayerDeleteRouteTests(unittest.TestCase):
    def test_self_delete_returns_unauthenticated_session_and_clears_cookie(self):
        response = Response()

        with patch("app.admin.router.PlayerService", return_value=_RoutePlayerService({
            "id": 7,
            "username": "Alice",
            "is_admin": True,
            "is_self": True,
        })):
            result = delete_player(
                player_id=7,
                request=Request({"type": "http", "path": "/", "headers": [(b"x-forwarded-proto", b"https")]}),
                response=response,
                user={"id": 7, "username": "Alice", "is_admin": True, "is_competitive": False},
                db_pool=object(),
            )

        self.assertTrue(result["self_deleted"])
        self.assertFalse(result["me"]["authenticated"])
        self.assertIn("foosball_session=", response.headers["set-cookie"])
        self.assertIn("Secure", response.headers["set-cookie"])

    def test_delete_validation_error_maps_to_bad_request(self):
        with patch("app.admin.router.PlayerService", return_value=_RoutePlayerService(
            error=ValidationError("At least one admin account is required")
        )):
            with self.assertRaises(HTTPException) as context:
                delete_player(
                    player_id=7,
                    request=Request({"type": "http", "path": "/", "headers": []}),
                    response=Response(),
                    user={"id": 2, "username": "Admin", "is_admin": True, "is_competitive": False},
                    db_pool=object(),
                )

        self.assertEqual(context.exception.status_code, 400)


class _DeactivationRepository:
    def __init__(self, status, active_admin_count=1, deactivate_result=True):
        self.status = status
        self.active_admin_count = active_admin_count
        self.deactivate_result = deactivate_result
        self.deactivated_player_id = None
        self.commits = 0
        self.rollbacks = 0

    def get_active_player_status(self, player_id):
        return self.status

    def count_active_admins(self):
        return self.active_admin_count

    def deactivate_player(self, player_id):
        self.deactivated_player_id = player_id
        return self.deactivate_result

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class _RoutePlayerService:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.closed = False

    def deactivate_player(self, player_id, *, actor_player_id=None):
        if self.error:
            raise self.error
        return self.result

    def close(self):
        self.closed = True


if __name__ == "__main__":
    unittest.main()
