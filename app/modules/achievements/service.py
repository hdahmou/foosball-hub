from __future__ import annotations

from typing import Any

from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.db.service import BaseService
from app.modules.achievements.catalog import (
    ACHIEVEMENT_CATALOG,
    ACHIEVEMENTS_BY_KEY,
    evaluate_player_season,
    serialize_achievement,
)
from app.modules.achievements.repository import Repository


class Service(BaseService[Repository]):
    def __init__(
        self,
        db_pool: ThreadedConnectionPool | None = None,
        *,
        conn: connection | None = None,
    ) -> None:
        self.repository = Repository(db_pool, conn=conn)

    def sync_season_for_players(
        self,
        season_id: int,
        player_ids: list[int] | None = None,
    ) -> list[dict[str, Any]]:
        """Re-evaluate seasonal achievements and diff-sync player_achievement.

        Runs inside the caller's transaction (does not commit). Returns the list
        of newly unlocked achievements across the evaluated players.
        """
        target_ids = (
            sorted({int(pid) for pid in player_ids})
            if player_ids is not None
            else self.repository.list_season_player_ids(season_id)
        )
        if not target_ids:
            return []

        games_by_player = self.repository.list_player_season_games(season_id, target_ids)
        stored_by_player = self.repository.list_stored_achievements(season_id, target_ids)

        newly_unlocked_raw: list[tuple[int, str, int | None, Any]] = []
        to_delete: list[int] = []

        for pid in target_ids:
            evaluations = evaluate_player_season(games_by_player.get(pid, []))
            stored = stored_by_player.get(pid, {})

            expected_unlocked = {
                key: result
                for key, result in evaluations.items()
                if result.unlocked and result.unlocked_at is not None
            }

            for key, result in expected_unlocked.items():
                existing = stored.get(key)
                if existing is None:
                    self.repository.insert_achievement(
                        player_id=pid,
                        season_id=season_id,
                        achievement_key=key,
                        game_id=result.game_id,
                        unlocked_at=result.unlocked_at,
                    )
                    newly_unlocked_raw.append((pid, key, result.game_id, result.unlocked_at))
                elif (
                    existing.get("fk_game") != result.game_id
                    or existing.get("unlocked_at") != result.unlocked_at
                ):
                    self.repository.update_achievement(
                        row_id=int(existing["id"]),
                        game_id=result.game_id,
                        unlocked_at=result.unlocked_at,
                    )

            for key, existing in stored.items():
                if key not in expected_unlocked:
                    to_delete.append(int(existing["id"]))

        if to_delete:
            self.repository.delete_achievements_by_ids(to_delete)

        if not newly_unlocked_raw:
            return []

        usernames = self.repository.get_usernames_by_ids(
            sorted({pid for pid, _, _, _ in newly_unlocked_raw})
        )
        unlocked_payload: list[dict[str, Any]] = []
        for pid, key, game_id, unlocked_at in newly_unlocked_raw:
            spec = ACHIEVEMENTS_BY_KEY[key]
            unlocked_payload.append(
                {
                    "player_id": pid,
                    "username": usernames.get(pid, f"Player {pid}"),
                    "key": spec.key,
                    "title": spec.title,
                    "description": spec.description,
                    "icon": spec.icon,
                    "game_id": game_id,
                    "unlocked_at": unlocked_at,
                }
            )
        return unlocked_payload

    def get_unlocked(self, player_id: int, season_id: int) -> list[dict[str, Any]]:
        """Return the name and icon of each achievement a player has in one season."""
        stored = self.repository.list_stored_achievements(season_id, [player_id]).get(player_id, {})
        return [
            {"key": spec.key, "title": spec.title, "icon": spec.icon}
            for spec in ACHIEVEMENT_CATALOG
            if spec.key in stored
        ]

    def get_player_season_achievements(
        self,
        player_id: int,
        season_id: int,
    ) -> list[dict[str, Any]]:
        """Return all catalog achievements with unlock state and progress for one season."""
        games = self.repository.list_player_season_games(season_id, [player_id]).get(player_id, [])
        stored = self.repository.list_stored_achievements(season_id, [player_id]).get(player_id, {})
        evaluations = evaluate_player_season(games)
        return [
            serialize_achievement(spec, evaluations[spec.key], stored_row=stored.get(spec.key))
            for spec in ACHIEVEMENT_CATALOG
        ]

    def backfill_all(self) -> int:
        """Sync achievements across every season and player; commits on success."""
        unlocked_count = 0
        try:
            self.repository.acquire_lock()
            for season_id in self.repository.list_season_ids():
                unlocked_count += len(self.sync_season_for_players(season_id))
            self.repository.commit()
            return unlocked_count
        except Exception:
            self.repository.rollback()
            raise
