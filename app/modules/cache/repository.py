from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import psycopg2.extras
from psycopg2.pool import SimpleConnectionPool

from app.db.repository import BaseRepository


class DateTimeEncoder(json.JSONEncoder):
    def default(self, obj: Any) -> Any:
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


class Repository(BaseRepository):
    def __init__(self, db_pool: SimpleConnectionPool):
        super().__init__(db_pool, autocommit=True)

    def get_cached_game_summary(self, game_id: int) -> dict[str, Any] | None:
        try:
            cursor = self.dict_cursor()
            cursor.execute(
                "SELECT data FROM game_summary_cache WHERE game_id = %s",
                (game_id,),
            )
            result = cursor.fetchone()
            cursor.close()
            return result["data"] if result else None
        except Exception as exc:
            self.rollback()
            raise exc

    def get_cached_game_summaries(self, game_ids: list[int]) -> dict[int, dict[str, Any]]:
        if not game_ids:
            return {}

        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT game_id, data
                FROM game_summary_cache
                WHERE game_id = ANY(%s)
                """,
                (game_ids,),
            )
            return {row["game_id"]: row["data"] for row in cursor.fetchall()}
        except Exception as exc:
            self.rollback()
            raise exc
        finally:
            cursor.close()

    def store_game_summary(self, game_id: int, summary_data: dict[str, Any]) -> None:
        try:
            cursor = self.cursor()
            cursor.execute(
                """
                INSERT INTO game_summary_cache (game_id, data)
                VALUES (%s, %s)
                ON CONFLICT (game_id) DO UPDATE SET data = EXCLUDED.data
                """,
                (game_id, json.dumps(summary_data, cls=DateTimeEncoder)),
            )
            self.commit()
            cursor.close()
        except Exception as exc:
            self.rollback()
            raise exc

    def store_game_summaries(self, summaries_by_game_id: dict[int, dict[str, Any]]) -> None:
        if not summaries_by_game_id:
            return

        values = [
            (game_id, json.dumps(summary_data, cls=DateTimeEncoder))
            for game_id, summary_data in summaries_by_game_id.items()
        ]

        cursor = self.cursor()
        try:
            psycopg2.extras.execute_values(
                cursor,
                """
                INSERT INTO game_summary_cache (game_id, data)
                VALUES %s
                ON CONFLICT (game_id) DO UPDATE SET data = EXCLUDED.data
                """,
                values,
            )
            self.commit()
        except Exception as exc:
            self.rollback()
            raise exc
        finally:
            cursor.close()

    def invalidate_cache_from_date(self, from_date: datetime) -> int:
        try:
            cursor = self.cursor()
            cursor.execute(
                """
                DELETE FROM game_summary_cache
                WHERE game_id IN (
                    SELECT id FROM game WHERE start_time >= %s
                )
                """,
                (from_date,),
            )
            deleted_count = cursor.rowcount
            self.commit()
            cursor.close()
            return deleted_count
        except Exception as exc:
            self.rollback()
            raise exc

    def invalidate_game_cache(self, game_id: int) -> bool:
        try:
            cursor = self.cursor()
            cursor.execute(
                "DELETE FROM game_summary_cache WHERE game_id = %s",
                (game_id,),
            )
            deleted = cursor.rowcount > 0
            self.commit()
            cursor.close()
            return deleted
        except Exception as exc:
            self.rollback()
            raise exc

    def clear_all_cache(self) -> int:
        try:
            cursor = self.cursor()
            cursor.execute("DELETE FROM game_summary_cache")
            deleted_count = cursor.rowcount
            self.commit()
            cursor.close()
            return deleted_count
        except Exception as exc:
            self.rollback()
            raise exc
