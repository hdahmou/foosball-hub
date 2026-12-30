from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import psycopg2.extras

from app.db.repository import BaseRepository
from app.modules.seasons.errors import NoSeasonError, NotFoundError


def utc_today() -> date:
    return datetime.now(UTC).date()


class SeasonRepositoryMixin(BaseRepository):
    def list_seasons(self) -> list[dict[str, Any]]:
        """Return all seasons, newest first, including seasons without games."""
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT id, start_date, end_date
                FROM season
                ORDER BY start_date DESC, id DESC
                """
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_seasons_with_stats(self) -> list[dict[str, Any]]:
        """Return all seasons with game and distinct player counts, newest first."""
        with self.dict_cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    s.id,
                    s.start_date,
                    s.end_date,
                    COUNT(DISTINCT g.id) AS games_count,
                    COUNT(DISTINCT pg.fk_player) AS players_count
                FROM season s
                LEFT JOIN game g ON g.fk_season = s.id
                LEFT JOIN player_game pg ON pg.fk_game = g.id
                GROUP BY s.id, s.start_date, s.end_date
                ORDER BY s.start_date DESC, s.id DESC
                """
            )
            return cursor.fetchall()

    def get_latest_season(self, *, before: date | None = None) -> dict[str, Any] | None:
        """Find the last scheduled season, optionally before a given start date."""
        with self.dict_cursor() as cursor:
            cursor.execute(
                """
                SELECT id, start_date, end_date
                FROM season
                WHERE %(before)s IS NULL OR start_date < %(before)s
                ORDER BY start_date DESC, id DESC
                LIMIT 1
                """,
                {"before": before},
            )
            return cursor.fetchone()

    def get_season_for_date(self, day: date) -> dict[str, Any] | None:
        with self.dict_cursor() as cursor:
            cursor.execute(
                """
                SELECT id, start_date, end_date
                FROM season
                WHERE start_date <= %(day)s
                  AND (end_date IS NULL OR end_date >= %(day)s)
                ORDER BY start_date DESC, id DESC
                LIMIT 1
                """,
                {"day": day},
            )
            return cursor.fetchone()

    def get_season_by_id(self, season_id: int) -> dict[str, Any] | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT id, start_date, end_date
                FROM season
                WHERE id = %s
                """,
                (season_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def get_latest_elos(
        self,
        season_id: int,
        player_ids: list[int],
        before: datetime | None = None,
    ) -> dict[int, float]:
        """Last recorded score for each player, strictly before a replay if supplied."""
        with self.cursor() as cursor:
            cursor.execute(
                """
                SELECT DISTINCT ON (pg.fk_player) pg.fk_player, pg.elo_score
                FROM player_game pg
                JOIN game g ON pg.fk_game = g.id
                WHERE g.fk_season = %s AND pg.fk_player = ANY(%s)
                  AND (%s IS NULL OR g.start_time < %s)
                ORDER BY pg.fk_player, g.start_time DESC, g.id DESC
                """,
                (season_id, player_ids, before, before),
            )
            return dict(cursor.fetchall())

    def get_peak_elos(self, season_id: int, player_ids: list[int]) -> dict[int, float]:
        with self.cursor() as cursor:
            cursor.execute(
                """
                SELECT pg.fk_player, MAX(pg.elo_score)
                FROM player_game pg
                JOIN game g ON pg.fk_game = g.id
                WHERE g.fk_season = %s AND pg.fk_player = ANY(%s)
                GROUP BY pg.fk_player
                """,
                (season_id, player_ids),
            )
            return dict(cursor.fetchall())


class SeasonalEloRepositoryMixin(SeasonRepositoryMixin):
    def acquire_advisory_lock(self, lock_id: int = 42) -> None:
        cursor = self.cursor()
        try:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (lock_id,))
        finally:
            cursor.close()

    def get_earliest_game_start_time_in_season(self, season_id: int) -> datetime | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT MIN(start_time) AS earliest_start_time
                FROM game
                WHERE fk_season = %s
                """,
                (season_id,),
            )
            result = cursor.fetchone()
            return result["earliest_start_time"] if result else None
        finally:
            cursor.close()

    def list_elo_history_rows(
        self,
        from_datetime: datetime,
        season_id: int,
    ) -> list[dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    g.id AS game_id,
                    g.start_time,
                    g.red_final_score,
                    g.blue_final_score,
                    pg.id AS player_game_id,
                    pg.fk_player AS player_id,
                    pg.side
                FROM game g
                JOIN player_game pg ON g.id = pg.fk_game
                WHERE g.fk_season = %s
                AND g.start_time >= %s
                ORDER BY g.start_time ASC, g.id ASC
                """,
                (season_id, from_datetime),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def update_player_game_elo_scores(self, updated_elo_scores: dict[int, float]) -> None:
        if not updated_elo_scores:
            return

        cursor = self.cursor()
        try:
            psycopg2.extras.execute_values(
                cursor,
                """
                UPDATE player_game AS pg
                SET elo_score = v.elo_score
                FROM (VALUES %s) AS v(id, elo_score)
                WHERE pg.id = v.id
                """,
                updated_elo_scores.items(),
                page_size=len(updated_elo_scores),
            )
        finally:
            cursor.close()


def get_selected_season(
    repository: SeasonRepositoryMixin,
    season_id: int | None = None,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    if season_id is None:
        season = repository.get_season_for_date(today or utc_today())
        if season is None:
            raise NoSeasonError("No season is active today")
        return season

    season = repository.get_season_by_id(season_id)
    if season is None:
        raise NotFoundError("Season not found")
    return season


class Repository(SeasonalEloRepositoryMixin):
    def insert_season(self, start_date: date) -> dict[str, Any]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                INSERT INTO season (start_date, end_date)
                VALUES (%s, NULL)
                RETURNING id, start_date, end_date
                """,
                (start_date,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def update_start_date(self, season_id: int, start_date: date) -> dict[str, Any]:
        with self.dict_cursor() as cursor:
            cursor.execute(
                """
                UPDATE season SET start_date = %s
                WHERE id = %s
                RETURNING id, start_date, end_date
                """,
                (start_date, season_id),
            )
            return cursor.fetchone()

    def close_season(self, season_id: int, end_date: date) -> None:
        cursor = self.cursor()
        try:
            cursor.execute(
                """
                UPDATE season
                SET end_date = %s
                WHERE id = %s
                """,
                (end_date, season_id),
            )
        finally:
            cursor.close()

    def reassign_games_to_season_from_date(self, start_date: date, season_id: int) -> None:
        cursor = self.cursor()
        try:
            cursor.execute(
                """
                UPDATE game
                SET fk_season = %s
                WHERE start_time >= (%s::timestamp AT TIME ZONE 'UTC')
                """,
                (season_id, start_date),
            )
        finally:
            cursor.close()
