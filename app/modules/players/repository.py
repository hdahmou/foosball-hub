from __future__ import annotations

from datetime import datetime
from typing import Any

from app.modules.seasons.repository import SeasonRepositoryMixin


class Repository(SeasonRepositoryMixin):
    def get_player_profile_meta(self, player_id: int) -> dict[str, Any] | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT id, username, is_competitive, is_admin
                FROM player
                WHERE id = %s AND is_active = true
                """,
                (player_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def get_last_game_at(self, player_id: int) -> datetime | None:
        with self.cursor() as cursor:
            cursor.execute(
                """
                SELECT MAX(g.start_time)
                FROM player_game pg
                JOIN game g ON g.id = pg.fk_game
                WHERE pg.fk_player = %s
                """,
                (player_id,),
            )
            return cursor.fetchone()[0]

    def get_players(self) -> list[dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                "SELECT id, username, is_competitive, is_admin FROM player WHERE is_active = true ORDER BY username ASC"
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_players_with_activity(self, current_season_id: int | None) -> list[dict[str, Any]]:
        """Return active players with last game timestamp and current-season participation."""
        with self.dict_cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    p.id,
                    p.username,
                    p.is_competitive,
                    p.is_admin,
                    MAX(g.start_time) AS last_game_at,
                    COALESCE(BOOL_OR(g.fk_season = %s), false) AS played_current_season
                FROM player p
                LEFT JOIN player_game pg ON pg.fk_player = p.id
                LEFT JOIN game g ON g.id = pg.fk_game
                WHERE p.is_active = true
                GROUP BY p.id, p.username, p.is_competitive, p.is_admin
                ORDER BY p.username ASC
                """,
                (current_season_id,),
            )
            return cursor.fetchall()

    def get_players_elo(self, season_id: int) -> list[dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                WITH ranked_games AS (
                    SELECT
                        pg.fk_player,
                        pg.elo_score,
                        ROW_NUMBER() OVER (
                            PARTITION BY pg.fk_player
                            ORDER BY g.start_time DESC, g.id DESC
                        ) AS rn
                    FROM player_game pg
                    JOIN game g ON pg.fk_game = g.id
                    WHERE g.fk_season = %s
                ),
                latest_games AS (
                    SELECT fk_player, elo_score
                    FROM ranked_games
                    WHERE rn = 1
                )
                SELECT
                    p.id AS player_id,
                    p.username,
                    lg.elo_score
                FROM player p
                JOIN latest_games lg
                    ON p.id = lg.fk_player
                WHERE p.is_active = true AND p.is_competitive = true
                ORDER BY elo_score DESC, p.username ASC
                """,
                (season_id,),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_player_profile_rows(self, player_id: int, season_id: int) -> list[dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    g.id AS game_id,
                    g.start_time,
                    gt.name AS game_type,
                    g.game_duration AS duration_seconds,
                    pg_target.side,
                    pg_target.initial_position,
                    CASE
                        WHEN pg_target.side = 'red' THEN g.red_final_score
                        ELSE g.blue_final_score
                    END AS player_score,
                    CASE
                        WHEN pg_target.side = 'red' THEN g.blue_final_score
                        ELSE g.red_final_score
                    END AS opponent_score,
                    pg_target.elo_score,
                    teammate.id AS teammate_id,
                    teammate.username AS teammate_username,
                    teammate.is_active AS teammate_is_active,
                    opponent.id AS opponent_id,
                    opponent.username AS opponent_username,
                    opponent.is_active AS opponent_is_active
                FROM player_game pg_target
                JOIN game g ON pg_target.fk_game = g.id
                JOIN game_type gt ON g.fk_game_type = gt.id
                JOIN player_game pg_teammate
                    ON pg_teammate.fk_game = pg_target.fk_game
                    AND pg_teammate.side = pg_target.side
                    AND pg_teammate.id != pg_target.id
                JOIN player teammate ON pg_teammate.fk_player = teammate.id
                JOIN player_game pg_opponent
                    ON pg_opponent.fk_game = pg_target.fk_game
                    AND pg_opponent.side != pg_target.side
                JOIN player opponent ON pg_opponent.fk_player = opponent.id
                WHERE pg_target.fk_player = %s
                AND g.fk_season = %s
                ORDER BY g.start_time ASC, g.id ASC, pg_opponent.initial_position ASC, opponent.id ASC
                """,
                (player_id, season_id),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_player_profile_swap_rows(self, player_id: int, season_id: int) -> list[dict[str, Any]]:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT
                    g.id AS game_id,
                    a.id AS action_id,
                    a.offset_time,
                    at.name AS action_type,
                    pg_actor.side
                FROM player_game pg_target
                JOIN game g ON pg_target.fk_game = g.id
                JOIN player_game pg_actor ON pg_actor.fk_game = g.id
                JOIN action a ON a.fk_player_game = pg_actor.id
                JOIN action_type at ON a.fk_action_type = at.id
                WHERE pg_target.fk_player = %s
                AND g.fk_season = %s
                AND at.name = 'swap_players'
                ORDER BY g.start_time ASC, g.id ASC, a.offset_time ASC, a.id ASC
                """,
                (player_id, season_id),
            )
            return cursor.fetchall()
        finally:
            cursor.close()

    def list_player_goal_counts(self, player_id: int, season_id: int) -> dict[int, int]:
        """Count positive scoring actions by a player per game in the selected season."""
        with self.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    g.id AS game_id,
                    COUNT(*) AS goals_scored
                FROM player_game pg
                JOIN game g ON pg.fk_game = g.id
                JOIN action a ON a.fk_player_game = pg.id
                JOIN action_type at ON a.fk_action_type = at.id
                WHERE pg.fk_player = %s
                AND g.fk_season = %s
                AND (at.actor_team_score_impact > 0 OR at.other_team_score_impact < 0)
                GROUP BY g.id
                """,
                (player_id, season_id),
            )
            return {int(game_id): int(count) for game_id, count in cursor.fetchall()}


    def get_player_id_by_username(self, username: str) -> int | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                "SELECT id FROM player WHERE LOWER(username) = LOWER(%s)",
                (username,),
            )
            result = cursor.fetchone()
            return result["id"] if result else None
        finally:
            cursor.close()

    def get_active_player_status(self, player_id: int) -> dict[str, Any] | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT id, username, is_admin
                FROM player
                WHERE id = %s AND is_active = true
                """,
                (player_id,),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def create_player(
        self,
        username: str,
        is_competitive: bool,
        password_hash: str,
        is_admin: bool = False,
    ) -> int:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                INSERT INTO player (username, is_competitive, is_admin, is_active, password_hash)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (username, is_competitive, is_admin, True, password_hash),
            )
            return cursor.fetchone()["id"]
        finally:
            cursor.close()

    def get_player_credentials(self, username: str) -> dict[str, Any] | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute(
                """
                SELECT id, username, is_competitive, is_admin, password_hash
                FROM player
                WHERE LOWER(username) = %s AND is_active = true
                """,
                (username.lower(),),
            )
            return cursor.fetchone()
        finally:
            cursor.close()

    def get_password_hash(self, player_id: int) -> str | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute("SELECT password_hash FROM player WHERE id = %s", (player_id,))
            result = cursor.fetchone()
            return result["password_hash"] if result else None
        finally:
            cursor.close()

    def update_password_hash(self, player_id: int, password_hash: str) -> bool:
        cursor = self.cursor()
        try:
            cursor.execute(
                "UPDATE player SET password_hash = %s WHERE id = %s",
                (password_hash, player_id),
            )
            return cursor.rowcount > 0
        finally:
            cursor.close()

    def get_username_by_id(self, player_id: int) -> str | None:
        cursor = self.dict_cursor()
        try:
            cursor.execute("SELECT username FROM player WHERE id = %s", (player_id,))
            result = cursor.fetchone()
            return result["username"] if result else None
        finally:
            cursor.close()

    def lock_competitive_status(self, player_id: int) -> bool | None:
        with self.cursor() as cursor:
            cursor.execute(
                "SELECT is_competitive FROM player WHERE id = %s AND is_active FOR UPDATE",
                (player_id,),
            )
            row = cursor.fetchone()
            return row[0] if row else None

    def get_last_competitive_switch(self, player_id: int) -> datetime | None:
        with self.cursor() as cursor:
            cursor.execute(
                "SELECT MAX(switch_at) FROM competitive_flag_switch WHERE fk_player = %s",
                (player_id,),
            )
            return cursor.fetchone()[0]

    def update_competitive_status(self, player_id: int, is_competitive: bool) -> datetime:
        """Update the locked player and return the time recorded for this switch."""
        with self.cursor() as cursor:
            cursor.execute(
                "UPDATE player SET is_competitive = %s WHERE id = %s",
                (is_competitive, player_id),
            )
            cursor.execute(
                """
                INSERT INTO competitive_flag_switch (fk_player, new_state, switch_at)
                VALUES (%s, %s, statement_timestamp())
                RETURNING switch_at
                """,
                (player_id, is_competitive),
            )
            return cursor.fetchone()[0]

    def update_admin_status(self, player_id: int, is_admin: bool) -> bool:
        cursor = self.cursor()
        try:
            cursor.execute(
                "UPDATE player SET is_admin = %s WHERE id = %s AND is_active = true",
                (is_admin, player_id),
            )
            return cursor.rowcount > 0
        finally:
            cursor.close()

    def deactivate_player(self, player_id: int) -> bool:
        cursor = self.cursor()
        try:
            cursor.execute(
                "UPDATE player SET is_active = false WHERE id = %s AND is_active = true",
                (player_id,),
            )
            return cursor.rowcount > 0
        finally:
            cursor.close()

    def acquire_setup_lock(self, lock_id: int = 44) -> None:
        with self.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (lock_id,))

    def count_active_admins(self) -> int:
        cursor = self.dict_cursor()
        try:
            cursor.execute("SELECT COUNT(*) AS count FROM player WHERE is_active = true AND is_admin = true")
            result = cursor.fetchone()
            return int(result["count"] if result else 0)
        finally:
            cursor.close()
