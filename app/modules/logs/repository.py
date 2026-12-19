from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any

import psycopg2.extras

from app.db.repository import BaseRepository


class Repository(BaseRepository):
    def log_telemetry_events(self, rows: Iterable[dict[str, Any]]) -> int:
        values = list(rows)
        if not values:
            return 0

        cursor = self.cursor()
        try:
            psycopg2.extras.execute_values(
                cursor,
                """
                INSERT INTO public.telemetry_event (
                    fk_player,
                    route,
                    event_name,
                    time,
                    properties
                ) VALUES %s
                """,
                [
                    (
                        row.get("player_id"),
                        row.get("route"),
                        row.get("event_name"),
                        row.get("time") or datetime.now(timezone.utc),
                        psycopg2.extras.Json(row.get("properties") or {}),
                    )
                    for row in values
                ],
            )
            self.commit()
            return len(values)
        finally:
            cursor.close()
