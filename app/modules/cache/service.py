from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg2.pool import SimpleConnectionPool

from app.modules.cache.repository import Repository


class Service:
    def __init__(self, db_pool: SimpleConnectionPool):
        self.repository = Repository(db_pool)

    def close(self) -> None:
        self.repository.close()

    def get_cached_game_summary(self, game_id: int) -> dict[str, Any] | None:
        return self.repository.get_cached_game_summary(game_id)

    def store_game_summary(self, game_id: int, summary_data: dict[str, Any]) -> None:
        self.repository.store_game_summary(game_id, summary_data)

    def invalidate_cache_from_date(self, from_date: datetime) -> int:
        return self.repository.invalidate_cache_from_date(from_date)

    def invalidate_game_cache(self, game_id: int) -> bool:
        return self.repository.invalidate_game_cache(game_id)

    def clear_all_cache(self) -> int:
        return self.repository.clear_all_cache()
