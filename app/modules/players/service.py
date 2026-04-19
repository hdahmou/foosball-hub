from __future__ import annotations

from fractions import Fraction
from typing import Any

from psycopg2.pool import SimpleConnectionPool

from app.modules.cache.service import Service as CacheService
from app.modules.players.auth import (
    get_init_password,
    hash_password,
    hash_password_bytes,
    verify_password,
)
from app.modules.players.errors import (
    AuthenticationError,
    DuplicateUsernameError,
    NotFoundError,
    ValidationError,
)
from app.modules.players.repository import Repository
from app.modules.seasons.repository import get_selected_season


class Service:
    def __init__(self, db_pool: SimpleConnectionPool):
        self.db_pool = db_pool
        self.repository = Repository(db_pool)

    def close(self) -> None:
        self.repository.close()

    def get_players(self) -> list[dict[str, Any]]:
        return self.repository.get_players()

    def get_players_elo(self, season_id: int | None = None) -> list[dict[str, Any]]:
        return self.repository.get_players_elo(get_selected_season(self.repository, season_id)["id"])

    def get_player_profile(
        self,
        player_id: int,
        season_id: int | None = None,
    ) -> dict[str, Any]:
        player_meta = self.repository.get_player_profile_meta(player_id)
        if player_meta is None:
            raise NotFoundError("User not found")

        resolved_season_id = get_selected_season(self.repository, season_id)["id"]
        rank_row = None
        if player_meta["is_competitive"]:
            rank_row = self.repository.get_competitive_rank_row(player_id, resolved_season_id)

        profile_rows = self.repository.list_player_profile_rows(player_id, resolved_season_id)
        return self._build_player_profile(
            player_meta=player_meta,
            rank_row=rank_row,
            profile_rows=profile_rows,
        )

    def register_player(
        self,
        username: str,
        is_competitive: bool,
        password: str,
    ) -> int:
        cleaned_username = username.strip()
        if not cleaned_username:
            raise ValidationError("Username cannot be empty")

        if self.repository.get_player_id_by_username(cleaned_username) is not None:
            raise DuplicateUsernameError("Username already exists")

        try:
            player_id = self.repository.create_player(
                username=cleaned_username,
                is_competitive=is_competitive,
                password_hash=hash_password(password),
            )
            self.repository.commit()
            return player_id
        except Exception as exc:
            self.repository.rollback()
            raise exc

    def login(self, username: str, password: str) -> dict[str, Any]:
        credentials = self.repository.get_player_credentials(username)
        if credentials is None:
            raise NotFoundError("User not found")

        if not verify_password(password, credentials["password_hash"]):
            raise AuthenticationError("Incorrect password")

        return {
            "id": credentials["id"],
            "username": credentials["username"],
            "is_competitive": credentials["is_competitive"],
        }

    def update_password(
        self,
        player_id: int,
        current_password: str,
        new_password: str,
    ) -> None:
        password_hash = self.repository.get_password_hash(player_id)
        if password_hash is None:
            raise NotFoundError("User not found")

        if not verify_password(current_password, password_hash):
            raise AuthenticationError("Incorrect current password")

        try:
            updated = self.repository.update_password_hash(player_id, hash_password(new_password))
            if not updated:
                raise NotFoundError("User not found")
            self.repository.commit()
        except Exception as exc:
            self.repository.rollback()
            raise exc

    def get_qr_id(self, player_id: int, secret_key: str) -> dict[str, str]:
        _, init_password = self._get_player_init_password(player_id, secret_key)
        return {"qr_id": init_password.decode("ascii")}

    def reset_password(self, player_id: int, secret_key: str) -> dict[str, str]:
        username, init_password = self._get_player_init_password(player_id, secret_key)

        try:
            updated = self.repository.update_password_hash(
                player_id,
                hash_password_bytes(init_password),
            )
            if not updated:
                raise NotFoundError("User not found")
            self.repository.commit()
            return {
                "username": username,
                "qr_code_content": init_password.decode("ascii"),
            }
        except Exception as exc:
            self.repository.rollback()
            raise exc

    def _get_player_init_password(self, player_id: int, secret_key: str) -> tuple[str, bytes]:
        username = self.repository.get_username_by_id(player_id)
        if username is None:
            raise NotFoundError("User not found")
        return username, get_init_password(player_id, username, secret_key)

    def update_competitive_status(self, player_id: int, is_competitive: bool) -> None:
        cache_service = None

        try:
            updated = self.repository.update_competitive_status(player_id, is_competitive)
            if not updated:
                raise NotFoundError("User not found")

            self.repository.log_competitive_switch(player_id, is_competitive)
            self.repository.commit()

            cache_service = CacheService(self.db_pool)
            try:
                cache_service.clear_all_cache()
            except Exception:
                pass
        except Exception as exc:
            self.repository.rollback()
            raise exc
        finally:
            if cache_service:
                cache_service.close()

    @classmethod
    def _build_player_profile(
        cls,
        player_meta: dict[str, Any],
        rank_row: dict[str, Any] | None,
        profile_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        games_by_id: dict[int, dict[str, Any]] = {}

        for row in profile_rows:
            game_id = row["game_id"]
            if game_id not in games_by_id:
                games_by_id[game_id] = {
                    "elo_score": float(row["elo_score"]),
                    "time_in_attack": float(row["time_in_attack"]),
                    "player_score": row["player_score"],
                    "opponent_score": row["opponent_score"],
                    "teammate": {
                        "id": row["teammate_id"],
                        "username": row["teammate_username"],
                    },
                    "opponents": {},
                }

            games_by_id[game_id]["opponents"][row["opponent_id"]] = {
                "id": row["opponent_id"],
                "username": row["opponent_username"],
            }

        elo_history = [1000.0]
        wins = 0
        losses = 0
        slider_values: list[float] = []
        partner_stats: dict[int, dict[str, Any]] = {}
        opponent_stats: dict[int, dict[str, Any]] = {}

        for game in games_by_id.values():
            elo_history.append(game["elo_score"])
            slider_values.append(game["time_in_attack"])

            is_win = game["player_score"] > game["opponent_score"]
            wins += int(is_win)
            losses += int(not is_win)

            cls._update_relation_stats(partner_stats, game["teammate"], is_win)
            for opponent in game["opponents"].values():
                cls._update_relation_stats(opponent_stats, opponent, is_win)

        ranking = {
            "rank": None,
            "elo": None,
            "elo_history": elo_history,
        }
        if player_meta["is_competitive"] and rank_row is not None:
            ranking["rank"] = rank_row["rank"]
            ranking["elo"] = float(rank_row["elo_score"])

        mean_slider = None
        if slider_values:
            mean_slider = sum(slider_values) / len(slider_values)

        return {
            "player": {
                "id": player_meta["id"],
                "username": player_meta["username"],
                "is_competitive": player_meta["is_competitive"],
            },
            "ranking": ranking,
            "record": {
                "wins": wins,
                "losses": losses,
            },
            "partners": cls._build_relation_block(partner_stats),
            "opponents": cls._build_relation_block(opponent_stats),
            "metrics": {
                "mean_slider": mean_slider,
            },
        }

    @staticmethod
    def _update_relation_stats(
        relation_stats: dict[int, dict[str, Any]],
        related_player: dict[str, Any],
        is_win: bool,
    ) -> None:
        player_id = related_player["id"]
        if player_id not in relation_stats:
            relation_stats[player_id] = {
                "player": {
                    "id": related_player["id"],
                    "username": related_player["username"],
                },
                "match_count": 0,
                "wins": 0,
            }

        relation_stats[player_id]["match_count"] += 1
        if is_win:
            relation_stats[player_id]["wins"] += 1

    @classmethod
    def _build_relation_block(
        cls,
        relation_stats: dict[int, dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "most_played": cls._select_relation_stat(relation_stats, mode="most_played"),
            "best": cls._select_relation_stat(relation_stats, mode="best"),
            "worst": cls._select_relation_stat(relation_stats, mode="worst"),
        }

    @classmethod
    def _select_relation_stat(
        cls,
        relation_stats: dict[int, dict[str, Any]],
        *,
        mode: str,
    ) -> dict[str, Any]:
        if not relation_stats:
            return cls._empty_relation_stat()

        stats = list(relation_stats.values())
        if mode == "most_played":
            selected = min(
                stats,
                key=lambda stat: (
                    -stat["match_count"],
                    stat["player"]["username"],
                    stat["player"]["id"],
                ),
            )
        elif mode == "best":
            selected = min(
                stats,
                key=lambda stat: (
                    -Fraction(stat["wins"], stat["match_count"]),
                    -stat["match_count"],
                    stat["player"]["username"],
                    stat["player"]["id"],
                ),
            )
        else:
            selected = min(
                stats,
                key=lambda stat: (
                    Fraction(stat["wins"], stat["match_count"]),
                    -stat["match_count"],
                    stat["player"]["username"],
                    stat["player"]["id"],
                ),
            )

        return cls._serialize_relation_stat(selected)

    @staticmethod
    def _serialize_relation_stat(stat: dict[str, Any]) -> dict[str, Any]:
        return {
            "player": stat["player"],
            "match_count": stat["match_count"],
            "win_rate": stat["wins"] / stat["match_count"],
        }

    @staticmethod
    def _empty_relation_stat() -> dict[str, Any]:
        return {
            "player": None,
            "match_count": 0,
            "win_rate": None,
        }
