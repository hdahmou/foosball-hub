import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, call, patch

from app.modules.players.errors import CompetitiveCooldownError, NotFoundError
from app.modules.players.repository import Repository
from app.modules.players.service import Service


class CompetitiveCooldownTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 31, 16, 45, tzinfo=UTC)
        clock = self.enterContext(patch("app.modules.players.service.datetime"))
        clock.now.return_value = self.now
        self.service = Service.__new__(Service)
        self.repo = self.service.repository = Mock(spec=Repository)
        self.repo.lock_competitive_status.return_value = False
        self.repo.get_last_competitive_switch.return_value = None
        self.repo.update_competitive_status.return_value = self.now

    def test_first_switch_locks_before_checking_and_uses_recorded_time(self):
        recorded_at = self.now + timedelta(milliseconds=30)
        self.repo.update_competitive_status.return_value = recorded_at

        available_at = self.service.update_competitive_status(7, True)

        self.assertEqual(available_at, recorded_at + timedelta(days=7))
        self.assertEqual(self.repo.method_calls, [
            call.lock_competitive_status(7),
            call.get_last_competitive_switch(7),
            call.update_competitive_status(7, True),
            call.commit(),
        ])

    def test_both_directions_are_blocked_until_the_full_seven_days_elapse(self):
        last_switch = self.now - timedelta(days=7) + timedelta(microseconds=1)
        self.repo.get_last_competitive_switch.return_value = last_switch
        for current in (True, False):
            with self.subTest(current=current):
                self.repo.reset_mock()
                self.repo.lock_competitive_status.return_value = current
                with self.assertRaises(CompetitiveCooldownError) as error:
                    self.service.update_competitive_status(7, not current)

                self.assertEqual(error.exception.available_at, self.now + timedelta(microseconds=1))
                self.repo.update_competitive_status.assert_not_called()
                self.repo.commit.assert_not_called()
                self.repo.rollback.assert_called_once_with()

    def test_allowed_at_exact_boundary_and_later(self):
        for age in (7, 8):
            with self.subTest(days=age):
                self.repo.reset_mock()
                self.repo.lock_competitive_status.return_value = True
                self.repo.get_last_competitive_switch.return_value = self.now - timedelta(days=age)
                self.assertIsNone(self.service.get_competitive_available_at(7))
                available_at = self.service.update_competitive_status(7, False)
                self.assertEqual(available_at, self.now + timedelta(days=7))
                self.repo.update_competitive_status.assert_called_once_with(7, False)
                self.repo.commit.assert_called_once_with()

    def test_repeated_state_neither_starts_nor_extends_a_cooldown(self):
        yesterday = self.now - timedelta(days=1)
        for previous, expected in ((None, None), (yesterday, yesterday + timedelta(days=7))):
            with self.subTest(previous=previous):
                self.repo.reset_mock()
                self.repo.get_last_competitive_switch.return_value = previous
                self.assertEqual(self.service.update_competitive_status(7, False), expected)
                self.repo.update_competitive_status.assert_not_called()
                self.repo.commit.assert_called_once_with()

    def test_missing_or_inactive_player_cannot_switch(self):
        self.repo.lock_competitive_status.return_value = None
        with self.assertRaises(NotFoundError):
            self.service.update_competitive_status(7, True)
        self.repo.get_last_competitive_switch.assert_not_called()
        self.repo.update_competitive_status.assert_not_called()
        self.repo.rollback.assert_called_once_with()

    def test_failed_switch_rolls_back(self):
        self.repo.update_competitive_status.side_effect = RuntimeError("insert failed")
        with self.assertRaisesRegex(RuntimeError, "insert failed"):
            self.service.update_competitive_status(7, True)
        self.repo.rollback.assert_called_once_with()
        self.repo.commit.assert_not_called()
