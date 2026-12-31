from __future__ import annotations

from datetime import UTC, datetime, timedelta
from fractions import Fraction
from typing import Any

from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.core.redaction import display_username as _display_username
from app.db.service import BaseService
from app.modules.games.elo import DEFAULT_ELO, get_starting_elos, resolve_elos
from app.modules.games.role_metrics import build_single_player_role_usage, combine_role_usages
from app.modules.players.auth import (
    BCRYPT_MAX_PASSWORD_BYTES,
    generate_reset_password,
    hash_password,
    is_password_supported_by_bcrypt,
    verify_password,
)
from app.modules.players.errors import (
    AuthenticationError,
    CompetitiveCooldownError,
    DuplicateUsernameError,
    NotFoundError,
    SetupAlreadyCompletedError,
    ValidationError,
)
from app.modules.players.repository import Repository
from app.modules.seasons.repository import get_selected_season


COMPETITIVE_COOLDOWN = timedelta(days=7)
# Games with (or against) the same player before they can be "best partner", "toughest opponent"…
MIN_RELATION_GAMES = 5


def _competitive_available_at(switched_at: datetime) -> datetime:
    return switched_at.astimezone(UTC) + COMPETITIVE_COOLDOWN


class Service(BaseService[Repository]):
    def __init__(
        self,
        db_pool: ThreadedConnectionPool | None = None,
        *,
        conn: connection | None = None,
    ) -> None:
        self.repository = Repository(db_pool, conn=conn)

    def has_active_admin(self) -> bool:
        return self.repository.count_active_admins() > 0

    def create_initial_admin(
        self,
        *,
        username: str,
        password: str,
        authorized: bool = True,
    ) -> dict[str, Any]:
        cleaned_username = username.strip()
        if not cleaned_username:
            raise ValidationError("Username cannot be empty")
        self._validate_new_password(password)

        try:
            self.repository.acquire_setup_lock()
            if self.repository.count_active_admins() > 0:
                raise SetupAlreadyCompletedError("Initial setup has already been completed")
            if not authorized:
                raise AuthenticationError("Invalid admin token")
            if self.repository.get_player_id_by_username(cleaned_username) is not None:
                raise DuplicateUsernameError("Username already exists")

            player_id = self.repository.create_player(
                username=cleaned_username,
                is_competitive=False,
                password_hash=hash_password(password),
                is_admin=True,
            )
            self.repository.commit()
            return {
                "id": int(player_id),
                "username": cleaned_username,
                "is_competitive": False,
                "is_admin": True,
            }
        except Exception:
            self.repository.rollback()
            raise

    def get_players(self) -> list[dict[str, Any]]:
        return self.repository.get_players()

    def get_players_with_activity(self, current_season_id: int | None = None) -> list[dict[str, Any]]:
        return self.repository.list_players_with_activity(current_season_id)

    def get_players_elo(self, season_id: int | None = None) -> list[dict[str, Any]]:
        return self.repository.get_players_elo(get_selected_season(self.repository, season_id)["id"])

    def get_starting_elos(self, player_ids: list[int], season_id: int | None = None) -> dict[int, float]:
        if not player_ids:
            return {}
        resolved_season_id = get_selected_season(self.repository, season_id)["id"]
        return get_starting_elos(self.repository, resolved_season_id, player_ids)

    def get_current_elos(self, player_ids: list[int], season_id: int | None = None) -> dict[int, float]:
        resolved_season_id = get_selected_season(self.repository, season_id)["id"]
        return resolve_elos(self.repository, resolved_season_id, player_ids)

    def get_player_current_elo(self, player_id: int, season_id: int | None = None) -> float:
        return self.get_current_elos([player_id], season_id)[player_id]

    def get_player_rank_summary(
        self,
        player_id: int,
        season_id: int | None = None,
    ) -> dict[str, int | None]:
        resolved_season_id = get_selected_season(self.repository, season_id)["id"]
        ranked = self.repository.get_players_elo(resolved_season_id)
        ranked_ids = [int(row["player_id"]) for row in ranked]
        rank = ranked_ids.index(player_id) + 1 if player_id in ranked_ids else None
        return {"rank": rank, "ranked_player_count": len(ranked_ids)}

    def _profile_rank_and_start(self, player_id: int, season_id: int) -> tuple[int | None, int, float]:
        ranked = self.repository.get_players_elo(season_id)
        ranked_ids = [int(row["player_id"]) for row in ranked]
        rank = ranked_ids.index(player_id) + 1 if player_id in ranked_ids else None
        starting_elo = get_starting_elos(self.repository, season_id, [player_id])[player_id]
        return rank, len(ranked_ids), starting_elo

    def get_player_card(self, player_id: int, season_id: int | None = None) -> dict[str, Any]:
        """Return who a player is and when they last played, in any season."""
        player_meta = self.repository.get_player_profile_meta(player_id)
        if player_meta is None:
            raise NotFoundError("User not found")
        return {
            "player": {"id": player_meta["id"], "username": player_meta["username"]},
            "season_id": get_selected_season(self.repository, season_id)["id"],
            "last_game_at": self.repository.get_last_game_at(player_id),
        }

    def get_player_profile(
        self,
        player_id: int,
        season_id: int | None = None,
        *,
        show_elo: bool = True,
    ) -> dict[str, Any]:
        """Return one player's season. Without show_elo everybody looks non-competitive: no Elo, no rank."""
        player_meta = self.repository.get_player_profile_meta(player_id)
        if player_meta is None:
            raise NotFoundError("User not found")
        if not show_elo:
            player_meta = {**player_meta, "is_competitive": False}

        resolved_season_id = get_selected_season(self.repository, season_id)["id"]
        rank: int | None = None
        ranked_player_count = 0
        starting_elo = DEFAULT_ELO
        if player_meta["is_competitive"]:
            rank, ranked_player_count, starting_elo = self._profile_rank_and_start(
                player_id,
                resolved_season_id,
            )

        profile_rows = self.repository.list_player_profile_rows(player_id, resolved_season_id)
        swap_rows = self.repository.list_player_profile_swap_rows(player_id, resolved_season_id)
        goal_counts = self.repository.list_player_goal_counts(player_id, resolved_season_id)
        profile = self._build_player_profile(
            player_meta=player_meta,
            rank=rank,
            ranked_player_count=ranked_player_count,
            starting_elo=starting_elo,
            profile_rows=profile_rows,
            swap_rows=swap_rows,
            goal_counts=goal_counts,
        )
        profile["season_id"] = resolved_season_id
        return profile

    def create_player(
        self,
        *,
        username: str,
        is_competitive: bool,
        is_admin: bool = False,
        password: str | None = None,
    ) -> dict[str, Any]:
        cleaned_username = username.strip()
        if not cleaned_username:
            raise ValidationError("Username cannot be empty")

        if self.repository.get_player_id_by_username(cleaned_username) is not None:
            raise DuplicateUsernameError("Username already exists")

        effective_password = password if password is not None else generate_reset_password()
        self._validate_new_password(effective_password)

        try:
            player_id = self.repository.create_player(
                username=cleaned_username,
                is_competitive=is_competitive,
                password_hash=hash_password(effective_password),
                is_admin=is_admin,
            )
            self.repository.commit()
            return {"player_id": player_id, "password": effective_password}
        except Exception as exc:
            self.repository.rollback()
            raise exc

    def register_player(
        self,
        username: str,
        is_competitive: bool,
        password: str | None = None,
        is_admin: bool = False,
    ) -> int:
        created = self.create_player(
            username=username,
            is_competitive=is_competitive,
            password=password,
            is_admin=is_admin,
        )
        return int(created["player_id"])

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
            "is_admin": bool(credentials.get("is_admin")),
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

        self._validate_new_password(new_password)

        try:
            updated = self.repository.update_password_hash(player_id, hash_password(new_password))
            if not updated:
                raise NotFoundError("User not found")
            self.repository.commit()
        except Exception as exc:
            self.repository.rollback()
            raise exc

    def reset_password(self, player_id: int) -> dict[str, str]:
        username = self.repository.get_username_by_id(player_id)
        if username is None:
            raise NotFoundError("User not found")

        new_password = generate_reset_password()
        try:
            updated = self.repository.update_password_hash(
                player_id,
                hash_password(new_password),
            )
            if not updated:
                raise NotFoundError("User not found")
            self.repository.commit()
            return {
                "username": username,
                "password": new_password,
                "qr_code_content": new_password,
            }
        except Exception as exc:
            self.repository.rollback()
            raise exc

    def _validate_new_password(self, password: str) -> None:
        if not is_password_supported_by_bcrypt(password):
            raise ValidationError(f"Password cannot be longer than {BCRYPT_MAX_PASSWORD_BYTES} bytes")

    def get_competitive_available_at(self, player_id: int) -> datetime | None:
        """Return the end of an active cooldown, or None if the player can switch now."""
        last_switch = self.repository.get_last_competitive_switch(player_id)
        if last_switch is None:
            return None
        available_at = _competitive_available_at(last_switch)
        return available_at if available_at > datetime.now(UTC) else None

    def update_competitive_status(self, player_id: int, is_competitive: bool) -> datetime | None:
        try:
            # Read history after taking the lock so we see any switch we waited for.
            current = self.repository.lock_competitive_status(player_id)
            if current is None:
                raise NotFoundError("User not found")

            available_at = self.get_competitive_available_at(player_id)
            if current != is_competitive:
                if available_at is not None:
                    raise CompetitiveCooldownError(available_at)
                switched_at = self.repository.update_competitive_status(player_id, is_competitive)
                available_at = _competitive_available_at(switched_at)

            self.repository.commit()
            return available_at
        except Exception:
            self.repository.rollback()
            raise

    def update_admin_status(self, player_id: int, is_admin: bool, *, actor_player_id: int | None = None) -> None:
        if actor_player_id is not None and int(actor_player_id) == int(player_id) and not is_admin:
            raise ValidationError("You cannot remove your own admin access")

        try:
            if not is_admin and self.repository.count_active_admins() <= 1:
                raise ValidationError("At least one admin account is required")

            updated = self.repository.update_admin_status(player_id, is_admin)
            if not updated:
                raise NotFoundError("User not found")
            self.repository.commit()
        except Exception as exc:
            self.repository.rollback()
            raise exc

    def deactivate_player(self, player_id: int, *, actor_player_id: int | None = None) -> dict[str, Any]:
        target = self.repository.get_active_player_status(player_id)
        if target is None:
            raise NotFoundError("User not found")

        try:
            if bool(target.get("is_admin")) and self.repository.count_active_admins() <= 1:
                raise ValidationError("At least one admin account is required")

            updated = self.repository.deactivate_player(player_id)
            if not updated:
                raise NotFoundError("User not found")
            self.repository.commit()
            return {
                "id": int(target["id"]),
                "username": str(target["username"]),
                "is_admin": bool(target.get("is_admin")),
                "is_self": actor_player_id is not None and int(actor_player_id) == int(player_id),
            }
        except Exception as exc:
            self.repository.rollback()
            raise exc

    @classmethod
    def _build_player_profile(
        cls,
        player_meta: dict[str, Any],
        rank: int | None,
        profile_rows: list[dict[str, Any]],
        swap_rows: list[dict[str, Any]] | None = None,
        starting_elo: float = DEFAULT_ELO,
        ranked_player_count: int = 0,
        goal_counts: dict[int, int] | None = None,
    ) -> dict[str, Any]:
        games_by_id: dict[int, dict[str, Any]] = {}
        swap_rows_by_game_id: dict[int, list[dict[str, Any]]] = {}
        goals_by_game = goal_counts or {}

        for row in swap_rows or []:
            swap_rows_by_game_id.setdefault(row["game_id"], []).append(row)

        for row in profile_rows:
            game_id = row["game_id"]
            if game_id not in games_by_id:
                initial_position = row.get("initial_position") or "attack"
                role_usage = build_single_player_role_usage(
                    side=row.get("side"),
                    initial_position=initial_position,
                    swap_actions=swap_rows_by_game_id.get(game_id, []),
                    duration_seconds=row.get("duration_seconds"),
                )
                dominant_role = (
                    "attack"
                    if role_usage["attack_share"] > 0.5
                    else "defense"
                    if role_usage["attack_share"] < 0.5
                    else initial_position
                )
                games_by_id[game_id] = {
                    "game_id": game_id,
                    "date": row.get("start_time"),
                    "game_type": row.get("game_type"),
                    "duration_seconds": row.get("duration_seconds"),
                    "side": row.get("side"),
                    "initial_position": initial_position,
                    "dominant_role": dominant_role,
                    "elo_score": float(row["elo_score"]),
                    "role_usage": role_usage,
                    "player_score": row["player_score"],
                    "opponent_score": row["opponent_score"],
                    "teammate": {
                        "id": row["teammate_id"],
                        "username": _display_username(row, "teammate_username", "teammate_is_active"),
                    },
                    "opponents": {},
                }

            games_by_id[game_id]["opponents"][row["opponent_id"]] = {
                "id": row["opponent_id"],
                "username": _display_username(row, "opponent_username", "opponent_is_active"),
            }

        is_competitive = bool(player_meta["is_competitive"])
        elo_history = [starting_elo]
        elo_series: list[dict[str, Any]] = []
        wins = 0
        losses = 0
        role_usage_values: list[dict[str, Any]] = []
        partner_stats: dict[int, dict[str, Any]] = {}
        opponent_stats: dict[int, dict[str, Any]] = {}
        role_stats = {
            "attack": {"games": 0, "wins": 0, "losses": 0},
            "defense": {"games": 0, "wins": 0, "losses": 0},
        }
        daily_counts: dict[str, int] = {}
        serialized_games: list[dict[str, Any]] = []
        current_win_streak = 0
        longest_win_streak = 0
        total_goals = 0
        max_goals_in_game = 0
        prev_elo = float(starting_elo)

        for game in games_by_id.values():
            elo_after = game["elo_score"]
            elo_delta = round(elo_after - prev_elo, 2) if is_competitive else None
            prev_elo = elo_after
            elo_history.append(elo_after)
            if is_competitive:
                elo_series.append(
                    {
                        "date": game["date"],
                        "game_id": game["game_id"],
                        "elo_after": elo_after,
                        "elo_delta": elo_delta,
                        "side": game["side"],
                        "initial_position": game["initial_position"],
                        "player_score": game["player_score"],
                        "opponent_score": game["opponent_score"],
                        # Ids only, to keep a long season small: the names are in partners and opponents.
                        "teammate_id": game["teammate"]["id"],
                        "opponent_ids": list(game["opponents"]),
                    }
                )

            role_usage_values.append(game["role_usage"])

            game_day = _iso_day(game["date"])
            if game_day is not None:
                daily_counts[game_day] = daily_counts.get(game_day, 0) + 1

            goals_scored = int(goals_by_game.get(game["game_id"], 0))
            total_goals += goals_scored
            max_goals_in_game = max(max_goals_in_game, goals_scored)

            is_win = game["player_score"] > game["opponent_score"]
            wins += int(is_win)
            losses += int(not is_win)
            current_win_streak = current_win_streak + 1 if is_win else 0
            longest_win_streak = max(longest_win_streak, current_win_streak)

            dominant_role = game["dominant_role"]
            if dominant_role in role_stats:
                role_stats[dominant_role]["games"] += 1
                role_stats[dominant_role]["wins"] += int(is_win)
                role_stats[dominant_role]["losses"] += int(not is_win)

            cls._update_relation_stats(partner_stats, game["teammate"], is_win)
            for opponent in game["opponents"].values():
                cls._update_relation_stats(opponent_stats, opponent, is_win)

            serialized_games.append(
                {
                    "game_id": game["game_id"],
                    "date": game["date"],
                    "game_type": game["game_type"],
                    "duration_seconds": game["duration_seconds"],
                    "side": game["side"],
                    "initial_position": game["initial_position"],
                    "dominant_role": dominant_role,
                    "role_usage": game["role_usage"],
                    "player_score": game["player_score"],
                    "opponent_score": game["opponent_score"],
                    "result": "win" if is_win else "loss",
                    "elo_after": elo_after if is_competitive else None,
                    "elo_delta": elo_delta,
                    "goals_scored": goals_scored,
                    "teammate": game["teammate"],
                    "opponents": list(game["opponents"].values()),
                }
            )

        if is_competitive:
            ranking = {
                "rank": rank,
                "ranked_player_count": ranked_player_count,
                "elo": elo_history[-1],
                "starting_elo": float(starting_elo),
                "peak_elo": max(elo_history),
                "elo_history": elo_history,
                "elo_series": elo_series,
            }
        else:
            ranking = {
                "rank": None,
                "ranked_player_count": 0,
                "elo": None,
                "starting_elo": None,
                "peak_elo": None,
                "elo_history": [],
                "elo_series": [],
            }

        role_usage = combine_role_usages(role_usage_values)

        def serialize_role_stat(role: str) -> dict[str, Any]:
            row = role_stats[role]
            return {
                "role": role,
                "games": row["games"],
                "wins": row["wins"],
                "losses": row["losses"],
                "win_rate": row["wins"] / row["games"] if row["games"] else None,
            }

        role_summary = [serialize_role_stat("attack"), serialize_role_stat("defense")]
        best_role = max(
            role_summary,
            key=lambda item: (
                item["win_rate"] if item["win_rate"] is not None else -1,
                item["games"],
            ),
        )
        if best_role["games"] == 0:
            best_role = {"role": None, "games": 0, "wins": 0, "losses": 0, "win_rate": None}

        serialized_games.sort(key=lambda game: (game["date"], game["game_id"]), reverse=True)
        daily_activity = [
            {"date": day, "games": count}
            for day, count in sorted(daily_counts.items())
        ]

        return {
            "player": {
                "id": player_meta["id"],
                "username": player_meta["username"],
                "is_competitive": is_competitive,
                "is_admin": bool(player_meta.get("is_admin")),
            },
            "ranking": ranking,
            "record": {
                "wins": wins,
                "losses": losses,
            },
            "goals": {
                "total": total_goals,
                "max_in_game": max_goals_in_game,
            },
            "daily_activity": daily_activity,
            "partners": cls._build_relation_block(partner_stats),
            "opponents": cls._build_relation_block(opponent_stats),
            "metrics": {
                "role_usage": role_usage,
                "current_elo": ranking["elo"],
                "role_performance": {
                    "by_role": role_summary,
                    "best_role": best_role,
                },
                "longest_win_streak": longest_win_streak,
            },
            "games": serialized_games,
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
        eligible = {
            pid: stat
            for pid, stat in relation_stats.items()
            if stat["match_count"] >= MIN_RELATION_GAMES
        }
        all_sorted = sorted(
            relation_stats.values(),
            key=lambda stat: (
                -stat["match_count"],
                -stat["wins"],
                stat["player"]["username"],
                stat["player"]["id"],
            ),
        )
        return {
            "min_games_required": MIN_RELATION_GAMES,
            "most_played": cls._select_relation_stat(relation_stats, mode="most_played"),
            "best": cls._select_relation_stat(eligible, mode="best"),
            "worst": cls._select_relation_stat(eligible, mode="worst"),
            "all": [cls._serialize_relation_stat(stat) for stat in all_sorted],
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
        match_count = stat["match_count"]
        wins = stat["wins"]
        return {
            "player": stat["player"],
            "match_count": match_count,
            "wins": wins,
            "losses": match_count - wins,
            "win_rate": wins / match_count,
        }

    @staticmethod
    def _empty_relation_stat() -> dict[str, Any]:
        return {
            "player": None,
            "match_count": 0,
            "wins": 0,
            "losses": 0,
            "win_rate": None,
        }


def _iso_day(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.astimezone(UTC).date().isoformat() if value.tzinfo else value.date().isoformat()
    if isinstance(value, str) and len(value) >= 10:
        return value[:10]
    return None
