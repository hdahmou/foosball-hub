from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from psycopg2.pool import SimpleConnectionPool

from app.modules.cache.service import Service as CacheService
from app.modules.games.elo import build_updated_elo_scores
from app.modules.seasons.errors import ValidationError
from app.modules.seasons.repository import Repository


class Service:
    def __init__(self, db_pool: SimpleConnectionPool):
        self.repository = Repository(db_pool)
        self.cache_service = CacheService(db_pool)

    def close(self) -> None:
        self.repository.close()
        self.cache_service.close()

    def list_seasons(self) -> list[dict[str, Any]]:
        return self.repository.list_seasons()

    def create_season(self, start_date: date) -> dict[str, Any]:
        lock_acquired = False

        try:
            self.repository.acquire_advisory_lock()
            lock_acquired = True

            latest_season = self.repository.get_latest_season()
            if latest_season is not None and start_date <= latest_season["start_date"]:
                raise ValidationError(
                    "Season start date must be after the latest season start date"
                )

            if latest_season is not None:
                self.repository.close_season(
                    season_id=latest_season["id"],
                    end_date=start_date - timedelta(days=1),
                )

            created_season = self.repository.insert_season(start_date=start_date)
            self.repository.reassign_games_to_season_from_date(
                start_date=start_date,
                season_id=created_season["id"],
            )

            earliest_game_start = self.repository.get_earliest_game_start_time_in_season(
                created_season["id"]
            )
            if earliest_game_start is not None:
                updated_elo_scores = build_updated_elo_scores(
                    repository=self.repository,
                    season_id=created_season["id"],
                    from_datetime=earliest_game_start,
                )
                self.repository.update_player_game_elo_scores(updated_elo_scores)

            self.repository.commit()

            if earliest_game_start is not None:
                self._invalidate_cache_from_date(earliest_game_start)

            return created_season
        except Exception:
            self.repository.rollback()
            raise
        finally:
            if lock_acquired:
                try:
                    self.repository.release_advisory_lock()
                    self.repository.commit()
                except Exception:
                    self.repository.rollback()

    def _invalidate_cache_from_date(self, from_date) -> None:
        try:
            self.cache_service.invalidate_cache_from_date(from_date)
        except Exception:
            pass
