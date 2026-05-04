from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg2.pool import SimpleConnectionPool

from app.modules.seasons.repository import SeasonalEloRepositoryMixin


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

    def insert_user_message(self, message: str) -> int:
        cursor = self.cursor()
        try:
            cursor.execute(
                "INSERT INTO user_message_history (message) VALUES (%s) RETURNING id",
                (message,),
            )
            return cursor.fetchone()[0]
        finally:
            cursor.close()

    def link_user_message_to_game(self, message_id: int, game_id: int) -> None:
        cursor = self.cursor()
        try:
            cursor.execute(
                "UPDATE user_message_history SET game_id = %s WHERE id = %s",
                (game_id, message_id),
            )
        finally:
            cursor.close()

    def unlink_messages_for_game(self, game_id: int) -> None:
        cursor = self.cursor()
        try:
            cursor.execute(
                "UPDATE user_message_history SET game_id = NULL WHERE game_id = %s",
                (game_id,),
            )
        finally:
            cursor.close()

    def load_action_types(self) -> dict[str, dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT id, name, actor_team_score_impact, other_team_score_impact
                FROM action_type
                """
            )
            action_types = {}
            for row in cursor.fetchall():
                action_types[row["name"]] = {
                    "id": row["id"],
                    "actor_impact": row["actor_team_score_impact"],
                    "other_impact": row["other_team_score_impact"],
                }
            return action_types
        finally:
            cursor.close()

    def insert_game_entry(
        self,
        game_type: str,
        game_date: datetime,
        season_id: int,
        red_score: int,
        blue_score: int,
        game_duration: int,
        registered_by_player_id: int | None = None,
    ) -> int:
        cursor = self.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO game (
                    start_time,
                    fk_season,
                    fk_game_type,
                    fk_registered_by_player,
                    red_final_score,
                    blue_final_score,
                    game_duration
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (game_date, season_id, game_type, registered_by_player_id, red_score, blue_score, game_duration),
            )
            return cursor.fetchone()[0]
        finally:
            cursor.close()

    def insert_player_game_entries(
        self,
        game_id: int,
        players_initial_position: list[dict[str, Any]],
    ) -> dict[int, int]:
        player_game_ids = {}
        cursor = self.dict_cursor()
        try:
            for player_info in players_initial_position:
                cursor.execute(
                    """
                    INSERT INTO player_game (
                        fk_game,
                        fk_player,
                        side,
                        elo_score,
                        initial_position
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        game_id,
                        player_info["id"],
                        player_info["side"],
                        -1,
                        player_info["position"],
                    ),
                )
                player_game_ids[player_info["id"]] = cursor.fetchone()["id"]
            return player_game_ids
        finally:
            cursor.close()

    def insert_actions(self, actions: list[dict[str, Any]]) -> None:
        cursor = self.dict_cursor()
        try:
            for action in actions:
                cursor.execute(
                    """
                    INSERT INTO action (offset_time, fk_action_type, position, fk_player_game)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        action["offset_time"],
                        action["fk_action_type"],
                        action["position"],
                        action["fk_player_game"],
                    ),
                )
        finally:
            cursor.close()

    def update_player_game_position_times(
        self,
        position_stats: list[dict[str, float | int]],
    ) -> None:
        cursor = self.cursor()
        try:
            for stats in position_stats:
                cursor.execute(
                    """
                    UPDATE player_game
                    SET time_in_attack = %s, time_in_defense = %s
                    WHERE id = %s
                    """,
                    (
                        stats["time_in_attack"],
                        stats["time_in_defense"],
                        stats["player_game_id"],
                    ),
                )
        finally:
            cursor.close()

    def get_game_context(self, game_id: int) -> dict[str, Any] | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT start_time, fk_season
                FROM game
                WHERE id = %s
                """,
                (game_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def delete_game(self, game_id: int) -> None:
        cursor = self.cursor()
        try:
            cursor.execute(
                """
                DELETE FROM action
                WHERE fk_player_game IN (
                    SELECT id
                    FROM player_game
                    WHERE fk_game = %s
                )
                """,
                (game_id,),
            )
            cursor.execute("DELETE FROM game WHERE id = %s", (game_id,))
        finally:
            cursor.close()

    def get_game_basic_info(self, game_id: int) -> dict[str, Any] | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    g.id,
                    g.start_time,
                    gt.name AS game_type,
                    g.red_final_score,
                    g.blue_final_score,
                    g.game_duration AS duration
                FROM game g
                JOIN game_type gt ON g.fk_game_type = gt.id
                WHERE g.id = %s
                """,
                (game_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def get_players_by_game(self, game_id: int) -> list[dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    p.id AS player_id,
                    p.username,
                    p.is_active,
                    p.is_competitive,
                    pg.id AS player_game_id,
                    pg.elo_score,
                    pg.side,
                    pg.initial_position
                FROM player_game pg
                JOIN player p ON pg.fk_player = p.id
                WHERE pg.fk_game = %s
                ORDER BY pg.side, pg.initial_position
                """,
                (game_id,),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_game_summary_player_rows(self, game_ids: list[int]) -> list[dict[str, Any]]:
        if not game_ids:
            return []

        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    g.id AS game_id,
                    g.start_time,
                    gt.name AS game_type,
                    g.red_final_score,
                    g.blue_final_score,
                    g.game_duration AS duration,
                    g.fk_registered_by_player AS registered_by_player_id,
                    registered_by.username AS registered_by_username,
                    registered_by.is_active AS registered_by_is_active,
                    registered_by.is_competitive AS registered_by_is_competitive,
                    p.id AS player_id,
                    p.username,
                    p.is_active,
                    p.is_competitive,
                    pg.id AS player_game_id,
                    pg.elo_score,
                    pg.side,
                    pg.initial_position
                FROM game g
                JOIN game_type gt ON g.fk_game_type = gt.id
                LEFT JOIN player registered_by ON g.fk_registered_by_player = registered_by.id
                JOIN player_game pg ON pg.fk_game = g.id
                JOIN player p ON pg.fk_player = p.id
                WHERE g.id = ANY(%s)
                ORDER BY g.start_time DESC, g.id DESC, pg.side, pg.initial_position
                """,
                (game_ids,),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def get_game_actions(self, game_id: int) -> list[dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    a.id AS action_id,
                    a.offset_time,
                    at.name AS action_type,
                    p.id AS player_id,
                    p.username,
                    p.is_active,
                    pg.side,
                    a.position
                FROM action a
                JOIN player_game pg ON a.fk_player_game = pg.id
                JOIN player p ON pg.fk_player = p.id
                JOIN action_type at ON a.fk_action_type = at.id
                WHERE pg.fk_game = %s
                ORDER BY a.offset_time, a.id
                """,
                (game_id,),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_action_frequency_rows_by_game_ids(
        self,
        game_ids: list[int],
    ) -> list[dict[str, Any]]:
        if not game_ids:
            return []

        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    pg.fk_game AS game_id,
                    a.fk_player_game AS player_game_id,
                    at.name AS action_type,
                    a.position,
                    COUNT(*) AS count
                FROM action a
                JOIN player_game pg ON a.fk_player_game = pg.id
                JOIN action_type at ON a.fk_action_type = at.id
                WHERE pg.fk_game = ANY(%s)
                AND at.name != 'swap_players'
                GROUP BY pg.fk_game, a.fk_player_game, at.name, a.position
                ORDER BY pg.fk_game DESC, a.fk_player_game, at.name, a.position
                """,
                (game_ids,),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_swap_action_rows_by_game_ids(
        self,
        game_ids: list[int],
    ) -> list[dict[str, Any]]:
        if not game_ids:
            return []

        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    pg.fk_game AS game_id,
                    a.id AS action_id,
                    a.offset_time,
                    at.name AS action_type,
                    pg.side
                FROM action a
                JOIN player_game pg ON a.fk_player_game = pg.id
                JOIN action_type at ON a.fk_action_type = at.id
                WHERE pg.fk_game = ANY(%s)
                AND at.name = 'swap_players'
                ORDER BY pg.fk_game DESC, a.offset_time ASC, a.id ASC
                """,
                (game_ids,),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_player_action_frequency_rows(self, player_game_id: int) -> list[dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    at.name AS action_type,
                    a.position,
                    COUNT(*) AS count
                FROM action a
                JOIN action_type at ON a.fk_action_type = at.id
                WHERE a.fk_player_game = %s
                AND at.name != 'swap_players'
                GROUP BY at.name, a.position
                """,
                (player_game_id,),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_game_ids(
        self,
        player_id: int | None = None,
        season_id: int | None = None,
        page: int | None = None,
        page_size: int | None = None,
    ) -> list[int]:
        cursor = self.dict_cursor()
        try:
            query_parts = [
                "SELECT g.id",
                "FROM game g",
            ]
            params: list[Any] = []
            conditions: list[str] = []

            if player_id is not None:
                query_parts.append("JOIN player_game pg ON g.id = pg.fk_game")
                conditions.append("pg.fk_player = %s")
                params.append(player_id)

            if season_id is not None:
                conditions.append("g.fk_season = %s")
                params.append(season_id)

            if conditions:
                query_parts.append(f"WHERE {' AND '.join(conditions)}")

            query_parts.append("ORDER BY g.start_time DESC")

            if page_size is not None:
                page_value = page if page is not None else 1
                offset = (page_value - 1) * page_size
                query_parts.append("LIMIT %s OFFSET %s")
                params.extend([page_size, offset])

            cursor.execute("\n".join(query_parts), tuple(params))
            return [row["id"] for row in cursor.fetchall()]
        finally:
            cursor.close()

    def list_game_registrants(self, game_ids: list[int]) -> dict[int, dict[str, Any] | None]:
        if not game_ids:
            return {}

        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    g.id AS game_id,
                    p.id AS player_id,
                    p.username,
                    p.is_active,
                    p.is_competitive
                FROM game g
                LEFT JOIN player p ON g.fk_registered_by_player = p.id
                WHERE g.id = ANY(%s)
                """,
                (game_ids,),
            )
            result = {}
            for row in cursor.fetchall():
                result[row["game_id"]] = (
                    {
                        "id": row["player_id"],
                        "username": row["username"],
                        "is_active": bool(row["is_active"]),
                        "is_competitive": bool(row["is_competitive"]),
                    }
                    if row["player_id"] is not None
                    else None
                )
            return result
        finally:
            cursor.close()
