from __future__ import annotations

from datetime import datetime
from typing import Any

from app.db.repository import BaseRepository
from app.modules.achievements.catalog import GAMELLE_ACTION_NAMES, PlayerSeasonGame


class Repository(BaseRepository):
    def acquire_lock(self, lock_id: int = 42) -> None:
        with self.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (lock_id,))

    def list_season_ids(self) -> list[int]:
        with self.cursor() as cursor:
            cursor.execute("SELECT id FROM season ORDER BY start_date ASC, id ASC")
            return [int(row[0]) for row in cursor.fetchall()]

    def list_season_player_ids(self, season_id: int) -> list[int]:
        """All players who have games or stored achievements in a season."""
        with self.cursor() as cursor:
            cursor.execute(
                """
                SELECT DISTINCT fk_player
                FROM (
                    SELECT pg.fk_player
                    FROM player_game pg
                    JOIN game g ON pg.fk_game = g.id
                    WHERE g.fk_season = %s
                    UNION
                    SELECT pa.fk_player
                    FROM player_achievement pa
                    WHERE pa.fk_season = %s
                ) AS players
                ORDER BY fk_player ASC
                """,
                (season_id, season_id),
            )
            return [int(row[0]) for row in cursor.fetchall()]

    def get_usernames_by_ids(self, player_ids: list[int]) -> dict[int, str]:
        if not player_ids:
            return {}
        with self.cursor() as cursor:
            cursor.execute(
                "SELECT id, username FROM player WHERE id = ANY(%s)",
                (list(player_ids),),
            )
            return {int(pid): str(name) for pid, name in cursor.fetchall()}

    def list_player_season_games(
        self,
        season_id: int,
        player_ids: list[int],
    ) -> dict[int, list[PlayerSeasonGame]]:
        if not player_ids:
            return {}
        grouped: dict[int, list[PlayerSeasonGame]] = {int(pid): [] for pid in player_ids}
        with self.dict_cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    pg.fk_player AS player_id,
                    g.id AS game_id,
                    g.start_time,
                    gt.name AS game_type,
                    g.game_duration AS duration_seconds,
                    CASE
                        WHEN pg.side = 'red' THEN g.red_final_score > g.blue_final_score
                        ELSE g.blue_final_score > g.red_final_score
                    END AS won,
                    COALESCE(
                        COUNT(a.id) FILTER (WHERE at.name = ANY(%s)),
                        0
                    ) AS gamelle_count
                FROM player_game pg
                JOIN game g ON pg.fk_game = g.id
                JOIN game_type gt ON g.fk_game_type = gt.id
                LEFT JOIN action a ON a.fk_player_game = pg.id
                LEFT JOIN action_type at ON a.fk_action_type = at.id
                WHERE g.fk_season = %s
                  AND pg.fk_player = ANY(%s)
                GROUP BY
                    pg.fk_player,
                    g.id,
                    g.start_time,
                    gt.name,
                    g.game_duration,
                    pg.side,
                    g.red_final_score,
                    g.blue_final_score
                ORDER BY pg.fk_player ASC, g.start_time ASC, g.id ASC
                """,
                (list(GAMELLE_ACTION_NAMES), season_id, list(player_ids)),
            )
            for row in cursor.fetchall():
                pid = int(row["player_id"])
                grouped.setdefault(pid, []).append(
                    PlayerSeasonGame(
                        game_id=int(row["game_id"]),
                        start_time=row["start_time"],
                        game_type=str(row["game_type"]),
                        duration_seconds=int(row["duration_seconds"] or 0),
                        won=bool(row["won"]),
                        gamelle_count=int(row["gamelle_count"] or 0),
                    )
                )
        return grouped

    def list_stored_achievements(
        self,
        season_id: int,
        player_ids: list[int],
    ) -> dict[int, dict[str, dict[str, Any]]]:
        if not player_ids:
            return {}
        grouped: dict[int, dict[str, dict[str, Any]]] = {int(pid): {} for pid in player_ids}
        with self.dict_cursor() as cursor:
            cursor.execute(
                """
                SELECT id, fk_player, fk_season, achievement_key, fk_game, unlocked_at
                FROM player_achievement
                WHERE fk_season = %s AND fk_player = ANY(%s)
                """,
                (season_id, list(player_ids)),
            )
            for row in cursor.fetchall():
                pid = int(row["fk_player"])
                grouped.setdefault(pid, {})[str(row["achievement_key"])] = dict(row)
        return grouped

    def insert_achievement(
        self,
        *,
        player_id: int,
        season_id: int,
        achievement_key: str,
        game_id: int | None,
        unlocked_at: datetime,
    ) -> None:
        with self.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO player_achievement (
                    fk_player,
                    fk_season,
                    achievement_key,
                    fk_game,
                    unlocked_at
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (fk_player, fk_season, achievement_key)
                DO UPDATE SET
                    fk_game = EXCLUDED.fk_game,
                    unlocked_at = EXCLUDED.unlocked_at
                """,
                (player_id, season_id, achievement_key, game_id, unlocked_at),
            )

    def update_achievement(
        self,
        *,
        row_id: int,
        game_id: int | None,
        unlocked_at: datetime,
    ) -> None:
        with self.cursor() as cursor:
            cursor.execute(
                """
                UPDATE player_achievement
                SET fk_game = %s, unlocked_at = %s
                WHERE id = %s
                """,
                (game_id, unlocked_at, row_id),
            )

    def delete_achievements_by_ids(self, row_ids: list[int]) -> None:
        if not row_ids:
            return
        with self.cursor() as cursor:
            cursor.execute(
                "DELETE FROM player_achievement WHERE id = ANY(%s)",
                (list(row_ids),),
            )
