import unittest
from datetime import date
from unittest.mock import Mock, call, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.admin.router import router
from app.modules.seasons.errors import NotFoundError, ValidationError
from app.modules.seasons.repository import Repository
from app.modules.seasons.service import Service
from app.web_ui.security import optional_web_user


class RescheduleSeasonTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("app.modules.seasons.service.utc_today", return_value=date(2027, 1, 10)))
        self.service = Service.__new__(Service)
        self.repo = self.service.repository = Mock(spec=Repository)
        self.season = {"id": 18, "start_date": date(2027, 2, 1), "end_date": date(2027, 2, 28)}
        self.repo.get_season_by_id.return_value = self.season
        self.repo.get_latest_season.return_value = {"id": 5, "start_date": date(2027, 1, 15)}

    def test_move_either_way_leaves_at_least_one_day_for_each_neighbor(self):
        for start, previous_end in (
            (date(2027, 1, 16), date(2027, 1, 15)),
            (date(2027, 2, 28), date(2027, 2, 27)),
        ):
            with self.subTest(start=start):
                self.repo.reset_mock()
                updated = {**self.season, "start_date": start}
                self.repo.update_start_date.return_value = updated
                self.assertEqual(self.service.reschedule_season(18, start), updated)
                self.assertEqual(self.repo.method_calls, [
                    call.acquire_advisory_lock(),
                    call.get_season_by_id(18),
                    call.get_latest_season(before=date(2027, 2, 1)),
                    call.close_season(season_id=5, end_date=previous_end),
                    call.update_start_date(18, start),
                    call.commit(),
                ])

    def test_first_season_can_move_to_tomorrow_without_a_predecessor(self):
        self.repo.get_latest_season.return_value = None
        self.season["end_date"] = None
        self.service.reschedule_season(18, date(2027, 1, 11))
        self.repo.close_season.assert_not_called()
        self.repo.update_start_date.assert_called_once_with(18, date(2027, 1, 11))
        self.repo.commit.assert_called_once_with()

    def test_cannot_move_into_the_past_today_or_across_a_neighbor(self):
        for start in (date(2027, 1, 9), date(2027, 1, 10), date(2027, 1, 14),
                      date(2027, 1, 15), date(2027, 3, 1), date(2027, 3, 2)):
            with self.subTest(start=start):
                self.repo.reset_mock()
                with self.assertRaises(ValidationError):
                    self.service.reschedule_season(18, start)
                self.assert_no_writes()
                self.repo.rollback.assert_called_once_with()

    def test_started_and_closed_seasons_cannot_be_edited(self):
        for end in (None, date(2027, 1, 9)):
            with self.subTest(end=end):
                self.season.update(start_date=date(2027, 1, 10) if end is None else date(2026, 12, 1), end_date=end)
                with self.assertRaisesRegex(ValidationError, "not started"):
                    self.service.reschedule_season(18, date(2027, 1, 11))
                self.assert_no_writes()

    def test_same_date_is_a_no_op(self):
        self.assertEqual(self.service.reschedule_season(18, self.season["start_date"]), self.season)
        self.assert_no_writes()
        self.repo.commit.assert_called_once_with()

    def test_missing_season_rolls_back(self):
        self.repo.get_season_by_id.return_value = None
        with self.assertRaises(NotFoundError):
            self.service.reschedule_season(999, date(2027, 1, 25))
        self.assert_no_writes()
        self.repo.rollback.assert_called_once_with()

    def test_second_write_failure_rolls_back_preceding_end_date(self):
        self.repo.update_start_date.side_effect = RuntimeError("update failed")
        with self.assertRaisesRegex(RuntimeError, "update failed"):
            self.service.reschedule_season(18, date(2027, 2, 8))
        self.repo.close_season.assert_called_once_with(season_id=5, end_date=date(2027, 2, 7))
        self.repo.rollback.assert_called_once_with()
        self.repo.commit.assert_not_called()

    def assert_no_writes(self):
        self.repo.close_season.assert_not_called()
        self.repo.update_start_date.assert_not_called()


class RescheduleRouteTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        app.state.db_pool = Mock()
        self.user = {"id": 7, "is_admin": True}
        app.dependency_overrides[optional_web_user] = lambda: self.user
        self.client = self.enterContext(TestClient(app))
        self.reschedule = self.enterContext(patch.object(Service, "reschedule_season"))

    def put(self):
        return self.client.put("/admin/api/seasons/18/start-date", json={"start_date": "2027-02-08"})

    def test_requires_an_admin(self):
        self.user["is_admin"] = False
        self.assertEqual(self.put().status_code, 403)
        self.user = None
        self.assertEqual(self.put().status_code, 401)
        self.reschedule.assert_not_called()

    def test_returns_updated_season_and_admin_data(self):
        self.reschedule.return_value = {"id": 18, "start_date": date(2027, 2, 8), "end_date": None}
        with patch("app.admin.router._admin_bootstrap_payload", return_value={"seasons": []}):
            response = self.put()
        self.reschedule.assert_called_once_with(18, date(2027, 2, 8))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["season"]["start_date"], "2027-02-08")
        self.assertIn("seasons", response.json()["bootstrap"])

    def test_rejects_unknown_seasons_and_invalid_dates(self):
        self.reschedule.side_effect = NotFoundError("Season not found")
        self.assertEqual(self.put().status_code, 404)
        self.reschedule.side_effect = ValidationError("Invalid date")
        self.assertEqual(self.put().status_code, 400)
