from __future__ import annotations

from datetime import date, datetime
from typing import Any

from psycopg2.pool import SimpleConnectionPool

from app.db.repository import BaseRepository
from app.modules.seasons.errors import NoSeasonError, NotFoundError


class SeasonRepositoryMixin(BaseRepository):
    def get_latest_season(self) -> dict[str, Any] | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT id, start_date, end_date
                FROM season
                ORDER BY start_date DESC, id DESC
                LIMIT 1
                """
            )
            return cursor.fetchone()
        finally:
            cursor.close()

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


class SeasonalEloRepositoryMixin(SeasonRepositoryMixin):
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

    def get_latest_elo(
        self,
        player_id: int,
        from_datetime: datetime,
        season_id: int,
    ) -> float:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT pg.elo_score AS latest_elo
                FROM player_game pg
                JOIN game g ON pg.fk_game = g.id
                WHERE pg.fk_player = %s
                AND g.fk_season = %s
                AND g.start_time < %s
                ORDER BY g.start_time DESC, g.id DESC
                LIMIT 1
                """,
                (player_id, season_id, from_datetime),
            )
            result = cursor.fetchone()
            return float(result["latest_elo"]) if result else 1000.0
        finally:
            cursor.close()

    def update_player_game_elo_scores(self, updated_elo_scores: dict[int, float]) -> None:
        cursor = self.dict_cursor()
        try:
            for player_game_id, new_elo in updated_elo_scores.items():
                cursor.execute(
                    "UPDATE player_game SET elo_score = %s WHERE id = %s",
                    (new_elo, player_game_id),
                )
        finally:
            cursor.close()


def get_selected_season(
    repository: SeasonRepositoryMixin,
    season_id: int | None = None,
) -> dict[str, Any]:
    if season_id is None:
        season = repository.get_latest_season()
        if season is None:
            raise NoSeasonError("No season configured")
        return season

    season = repository.get_season_by_id(season_id)
    if season is None:
        raise NotFoundError("Season not found")
    return season


def season_contains_datetime(season: dict[str, Any], value: datetime) -> bool:
    current_day = value.date()
    if current_day < season["start_date"]:
        return False
    if season["end_date"] is not None and current_day > season["end_date"]:
        return False
    return True


class Repository(SeasonalEloRepositoryMixin):
    def __init__(self, db_pool: SimpleConnectionPool):
        super().__init__(db_pool)

    def acquire_advisory_lock(self, lock_id: int = 42) -> None:
        cursor = self.cursor()
        try:
            cursor.execute("SELECT pg_advisory_lock(%s)", (lock_id,))
        finally:
            cursor.close()

    def release_advisory_lock(self, lock_id: int = 42) -> None:
        cursor = self.cursor()
        try:
            cursor.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
        finally:
            cursor.close()

    def list_seasons(self) -> list[dict[str, Any]]:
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
                WHERE start_time::date >= %s
                """,
                (season_id, start_date),
            )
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
