from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.db.service import BaseService
from app.modules.achievements.service import Service as AchievementService
from app.modules.games.elo import recalculate_full_season
from app.modules.seasons.errors import ValidationError
from app.modules.seasons.repository import Repository, get_selected_season, utc_today


class Service(BaseService[Repository]):
    def __init__(
        self,
        db_pool: ThreadedConnectionPool | None = None,
        *,
        conn: connection | None = None,
    ) -> None:
        self.repository = Repository(db_pool, conn=conn)

    def list_seasons(self) -> list[dict[str, Any]]:
        return self.repository.list_seasons()

    def list_seasons_with_stats(self) -> list[dict[str, Any]]:
        return self.repository.list_seasons_with_stats()

    def _set_previous_end_date(self, previous: dict[str, Any] | None, start_date: date) -> None:
        if previous is None:
            return
        if start_date <= previous["start_date"]:
            raise ValidationError(f"Start date must be after the previous season's start on {previous['start_date']}")
        self.repository.close_season(
            season_id=previous["id"],
            end_date=start_date - timedelta(days=1),
        )

    def create_season(self, start_date: date) -> dict[str, Any]:
        try:
            self.repository.acquire_advisory_lock()
            previous = self.repository.get_latest_season()
            self._set_previous_end_date(previous, start_date)

            created_season = self.repository.insert_season(start_date=start_date)
            self.repository.reassign_games_to_season_from_date(
                start_date=start_date,
                season_id=created_season["id"],
            )

            recalculate_full_season(self.repository, created_season["id"])
            conn = getattr(self.repository, "conn", None)
            if conn is not None:
                achievements = AchievementService(conn=conn)
                if previous is not None:
                    achievements.sync_season_for_players(int(previous["id"]))
                achievements.sync_season_for_players(int(created_season["id"]))

            self.repository.commit()
            return created_season
        except Exception:
            self.repository.rollback()
            raise

    def reschedule_season(self, season_id: int, start_date: date) -> dict[str, Any]:
        try:
            self.repository.acquire_advisory_lock()
            season = get_selected_season(self.repository, season_id)
            today = utc_today()
            if season["start_date"] <= today:
                raise ValidationError("Only seasons that have not started can be rescheduled")
            if start_date <= today:
                raise ValidationError("The new start date must be in the future (UTC)")
            # A scheduled season ends the day before its successor starts.
            if season["end_date"] is not None and start_date > season["end_date"]:
                raise ValidationError(f"Start date must be on or before {season['end_date']}")

            if start_date != season["start_date"]:
                previous = self.repository.get_latest_season(before=season["start_date"])
                self._set_previous_end_date(previous, start_date)
                season = self.repository.update_start_date(season_id, start_date)

            self.repository.commit()
            return season
        except Exception:
            self.repository.rollback()
            raise
