from __future__ import annotations

from typing import Any

from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.core.redaction import display_username as _display_username
from app.db.service import BaseService
from app.modules.achievements.service import Service as AchievementService
from app.modules.games.action_catalog import ActionCatalog
from app.modules.games.elo import (
    build_updated_elo_scores,
    elo_predecessors,
    get_starting_elos,
    recalculate_full_season,
)
from app.modules.games.errors import InvalidMessageError, NotFoundError
from app.modules.games.parser import parse_game_string
from app.modules.games.repository import Repository
from app.modules.games.role_metrics import build_role_usage_by_player_game
from app.modules.seasons.repository import get_selected_season, utc_today


class Service(BaseService[Repository]):
    action_catalog: ActionCatalog | None = None

    def __init__(
        self,
        db_pool: ThreadedConnectionPool | None = None,
        action_catalog: ActionCatalog | None = None,
        *,
        conn: connection | None = None,
    ) -> None:
        self.repository = Repository(db_pool, conn=conn)
        self.action_catalog = action_catalog
        self.last_unlocked_achievements: list[dict[str, Any]] = []

    def _sync_achievements(
        self,
        season_id: int,
        player_ids: list[int],
    ) -> list[dict[str, Any]]:
        conn = getattr(self.repository, "conn", None)
        if conn is None or not player_ids:
            return []
        return AchievementService(conn=conn).sync_season_for_players(season_id, player_ids)

    def add_game(self, b64_message: str, registered_by_player_id: int | None = None) -> int:
        today = utc_today()
        try:
            self.repository.acquire_advisory_lock()
            message_id = self.repository.insert_user_message(b64_message)
            parsed_game = parse_game_string(b64_message=b64_message)
            game_actions = parsed_game["game_actions"]

            if not game_actions:
                raise InvalidMessageError("Game message does not contain any actions")

            action_catalog = self._require_action_catalog()
            action_catalog.validate_live_actions(
                game_type=int(parsed_game["game_type"]),
                actions=game_actions,
            )
            player_ids = [int(player["id"]) for player in parsed_game["players_initial_position"]]
            active_player_ids = self.repository.get_active_player_ids(player_ids)
            inactive_ids = sorted(pid for pid in player_ids if pid not in active_player_ids)
            if inactive_ids:
                raise InvalidMessageError(
                    "All four players must be active "
                    f"(unavailable player IDs: {', '.join(map(str, inactive_ids))})"
                )
            red_score, blue_score = self._calculate_scores(game_actions, action_catalog)
            game_date = parsed_game["game_date"]
            season = get_selected_season(self.repository, today=today)
            if not season["start_date"] <= game_date.date() <= today:
                raise InvalidMessageError(
                    f"Game date must be between {season['start_date']} and {today} (UTC)"
                )

            game_duration = parsed_game.get("game_duration") or game_actions[-1]["offset_time"]
            game_id = self.repository.insert_game_entry(
                game_type=parsed_game["game_type"],
                game_date=game_date,
                season_id=season["id"],
                red_score=red_score,
                blue_score=blue_score,
                game_duration=game_duration,
                registered_by_player_id=registered_by_player_id,
            )
            player_game_ids = self.repository.insert_player_game_entries(
                game_id=game_id,
                players_initial_position=parsed_game["players_initial_position"],
            )
            actions = self._build_processed_actions(
                game_actions=game_actions,
                player_game_ids=player_game_ids,
                players_initial_position=parsed_game["players_initial_position"],
                action_catalog=action_catalog,
            )
            self.repository.insert_actions(actions)
            self.repository.update_player_game_position_times(
                self._build_position_stats(
                    game_actions=game_actions,
                    player_game_ids=player_game_ids,
                    players_initial_position=parsed_game["players_initial_position"],
                    game_duration=game_duration,
                )
            )
            self.repository.link_user_message_to_game(message_id=message_id, game_id=game_id)

            updated_elo_scores = build_updated_elo_scores(
                repository=self.repository,
                season_id=season["id"],
                from_datetime=game_date,
            )
            self.repository.update_player_game_elo_scores(updated_elo_scores)
            self.last_unlocked_achievements = self._sync_achievements(season["id"], player_ids)
            self.repository.commit()
            return game_id
        except Exception:
            self.repository.rollback()
            raise

    def _require_action_catalog(self) -> ActionCatalog:
        if self.action_catalog is None:
            raise RuntimeError("Action catalog is required to add games")
        return self.action_catalog

    def delete_game(self, game_id: int) -> None:
        try:
            self.repository.acquire_advisory_lock()
            game_context = self.repository.get_game_context(game_id)
            if game_context is None:
                raise NotFoundError("Game not found")

            affected_player_ids = (
                [int(row["player_id"]) for row in self.repository.get_players_by_game(game_id)]
                if getattr(self.repository, "conn", None) is not None
                and hasattr(self.repository, "get_players_by_game")
                else []
            )
            self.repository.unlink_messages_for_game(game_id)
            self.repository.delete_game(game_id)
            updated_elo_scores = build_updated_elo_scores(
                repository=self.repository,
                season_id=game_context["fk_season"],
                from_datetime=game_context["start_time"],
            )
            self.repository.update_player_game_elo_scores(updated_elo_scores)
            self._recalculate_dependent_seasons(game_context["fk_season"])
            self._sync_achievements(game_context["fk_season"], affected_player_ids)
            self.repository.commit()
        except Exception:
            self.repository.rollback()
            raise

    def _recalculate_dependent_seasons(self, season_id: int) -> None:
        # Write each season before the next one reads its peaks, even when
        # the deleted game left no later matches in its own season.
        for current_id, previous_id in elo_predecessors(self.repository).items():
            if previous_id == season_id:
                recalculate_full_season(self.repository, current_id)
                season_id = current_id

    def get_elo_deltas_for_games(
        self,
        season_id: int,
        game_ids: list[int],
    ) -> dict[int, dict[int, float]]:
        """Return {game_id: {player_id: elo_delta}} for the requested games in a season."""
        if not game_ids or not hasattr(self.repository, "list_elo_transitions_for_games"):
            return {}

        rows = self.repository.list_elo_transitions_for_games(season_id, game_ids)
        if not rows:
            return {}

        missing_start_ids = sorted({
            int(row["player_id"])
            for row in rows
            if row.get("prev_elo_score") is None
        })
        starting_elos = (
            get_starting_elos(self.repository, season_id, missing_start_ids)
            if missing_start_ids
            else {}
        )

        deltas: dict[int, dict[int, float]] = {}
        for row in rows:
            gid = int(row["game_id"])
            pid = int(row["player_id"])
            prev_elo = row.get("prev_elo_score")
            before = float(prev_elo) if prev_elo is not None else float(starting_elos[pid])
            after = float(row["elo_score"])
            deltas.setdefault(gid, {})[pid] = round(after - before, 2)
        return deltas

    def get_scoring_actions_by_game_ids(
        self,
        game_ids: list[int],
    ) -> dict[int, list[dict[str, Any]]]:
        if not game_ids:
            return {}
        rows = self.repository.list_scoring_actions_by_game_ids(game_ids)
        grouped: dict[int, list[dict[str, Any]]] = {}
        for row in rows:
            grouped.setdefault(int(row["game_id"]), []).append(row)
        return grouped

    def get_latest_game_with_actions(
        self,
        season_id: int | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        resolved_season_id = get_selected_season(self.repository, season_id)["id"]
        game_ids = self.repository.list_game_ids(season_id=resolved_season_id, limit=1, offset=0)
        if not game_ids:
            return None
        game_info = self.repository.get_game_basic_info(game_ids[0])
        if not game_info:
            return None
        actions = self.repository.get_game_actions(game_ids[0])
        return game_info, actions

    def get_game_detail(self, game_id: int) -> dict[str, Any] | None:
        """Load summary and timeline for one game in a single pass."""
        loaded = self._load_single_game_context(game_id, include_action_frequencies=True)
        if loaded is None:
            return None
        return {
            "summary": self._build_game_summary_payload(loaded),
            "timeline": self._build_game_timeline_payload(loaded),
        }

    def get_game_timeline(self, game_id: int) -> dict[str, Any] | None:
        loaded = self._load_single_game_context(game_id, include_action_frequencies=False)
        if loaded is None:
            return None
        return self._build_game_timeline_payload(loaded)

    def get_game_summary(self, game_id: int) -> dict[str, Any] | None:
        loaded = self._load_single_game_context(game_id, include_action_frequencies=True)
        if loaded is None:
            return None
        return self._build_game_summary_payload(loaded)

    def _load_single_game_context(
        self,
        game_id: int,
        *,
        include_action_frequencies: bool,
    ) -> dict[str, Any] | None:
        game_info = self.repository.get_game_basic_info(game_id)
        if not game_info:
            return None

        players = self.repository.get_players_by_game(game_id)
        actions = self.repository.get_game_actions(game_id)
        role_usage = build_role_usage_by_player_game(
            players=players,
            actions=actions,
            duration_seconds=game_info["duration"],
        )
        elo_deltas = (
            self.get_elo_deltas_for_games(int(game_info["season_id"]), [game_id]).get(game_id)
            if game_info.get("season_id") is not None
            else None
        )
        action_frequencies: dict[int, dict[str, dict[str, int]]] | None = None
        if include_action_frequencies:
            freq_rows = self.repository.list_action_frequency_rows_by_game_ids([game_id])
            action_frequencies = self._build_action_frequency_maps_by_player_game(freq_rows)

        return {
            "game_info": game_info,
            "players": players,
            "actions": actions,
            "role_usage": role_usage,
            "elo_deltas": elo_deltas,
            "action_frequencies": action_frequencies,
        }

    def _build_game_summary_payload(self, loaded: dict[str, Any]) -> dict[str, Any]:
        game_info = loaded["game_info"]
        teams = self._organize_players_by_team(
            loaded["players"],
            action_frequencies_by_player_game=loaded["action_frequencies"],
            role_usage_by_player_game=loaded["role_usage"],
            elo_deltas_by_player=loaded["elo_deltas"],
        )
        return {
            "game_id": game_info["id"],
            "season_id": game_info.get("season_id"),
            "date": game_info["start_time"],
            "game_type": game_info["game_type"],
            "red_score": game_info["red_final_score"],
            "blue_score": game_info["blue_final_score"],
            "duration_seconds": game_info["duration"],
            "red_team": teams["red_team"],
            "blue_team": teams["blue_team"],
        }

    def _build_game_timeline_payload(self, loaded: dict[str, Any]) -> dict[str, Any]:
        game_info = loaded["game_info"]
        players = loaded["players"]
        actions = loaded["actions"]
        teams = self._organize_players_by_team(
            players,
            role_usage_by_player_game=loaded["role_usage"],
            elo_deltas_by_player=loaded["elo_deltas"],
        )

        position_state: dict[str, dict[str, dict[str, Any]]] = {"red": {}, "blue": {}}
        for player in players:
            side = player["side"]
            position = player.get("initial_position") or "attack"
            position_state.setdefault(side, {})[position] = {
                "player_id": player["player_id"],
                "username": _display_username(player),
                "position": position,
            }

        def snapshot_positions() -> dict[str, dict[str, dict[str, Any] | None]]:
            return {
                side: {
                    position: (
                        dict(position_state.get(side, {}).get(position))
                        if position_state.get(side, {}).get(position)
                        else None
                    )
                    for position in ("attack", "defense")
                }
                for side in ("red", "blue")
            }

        def swap_side(side: str) -> None:
            side_positions = position_state.setdefault(side, {})
            side_positions["attack"], side_positions["defense"] = (
                side_positions.get("defense"),
                side_positions.get("attack"),
            )
            for position in ("attack", "defense"):
                if side_positions.get(position):
                    side_positions[position]["position"] = position

        def current_position_for(player_id: int, side: str, fallback: str | None) -> str:
            for position in ("attack", "defense"):
                occupant = position_state.get(side, {}).get(position)
                if occupant and occupant.get("player_id") == player_id:
                    return position
            return fallback or ""

        timeline = []
        running_red = 0
        running_blue = 0
        for action in actions:
            action_type = action["action_type"]
            side = action["side"]
            if action_type == "swap_players":
                swap_side(side)
                entry: dict[str, Any] = {
                    "time": action["offset_time"],
                    "action_type": action_type,
                    "player_id": None,
                    "player_username": None,
                    "side": side,
                    "position": None,
                    "positions": snapshot_positions(),
                }
                if self.action_catalog is not None:
                    entry["red_score"] = running_red
                    entry["blue_score"] = running_blue
                timeline.append(entry)
                continue

            if self.action_catalog is not None:
                red_delta, blue_delta = self.action_catalog.score_delta(
                    {"name": action_type, "side": side}
                )
                running_red += red_delta
                running_blue += blue_delta

            actor_position = current_position_for(
                int(action.get("player_id") or 0),
                side,
                action.get("position"),
            )
            entry = {
                "time": action["offset_time"],
                "action_type": action_type,
                "player_id": action.get("player_id"),
                "player_username": _display_username(action),
                "side": side,
                "position": actor_position,
                "positions": snapshot_positions(),
            }
            if self.action_catalog is not None:
                entry["red_score"] = running_red
                entry["blue_score"] = running_blue
            timeline.append(entry)

        return {
            "game_id": game_info["id"],
            "start_time": game_info["start_time"],
            "game_type": game_info["game_type"],
            "final_score_red": game_info["red_final_score"],
            "final_score_blue": game_info["blue_final_score"],
            "red_team": teams["red_team"],
            "blue_team": teams["blue_team"],
            "timeline": timeline,
        }

    def list_games_page(
        self,
        *,
        season_id: int | None = None,
        player_ids: list[int] | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        resolved_season_id = get_selected_season(self.repository, season_id)["id"]
        total_count = self.repository.count_games(
            season_id=resolved_season_id,
            player_ids=player_ids,
        )
        game_ids = self.repository.list_game_ids(
            season_id=resolved_season_id,
            player_ids=player_ids,
            limit=limit,
            offset=offset,
        )
        games = self._hydrate_games(game_ids)
        matching_players = (
            self.repository.list_players_in_filtered_games(
                season_id=resolved_season_id,
                player_ids=player_ids,
            )
            if hasattr(self.repository, "list_players_in_filtered_games")
            else []
        )
        return {
            "season_id": resolved_season_id,
            "games": games,
            "matching_players": matching_players,
            "total_count": total_count,
            "has_more": offset + len(games) < total_count,
        }

    def list_admin_games(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        total_count = self.repository.count_games()
        game_ids = self.repository.list_game_ids(limit=limit, offset=offset)
        games = self._hydrate_games(game_ids)
        return {
            "games": games,
            "total_count": total_count,
            "has_more": offset + len(games) < total_count,
        }

    def get_admin_game(self, game_id: int) -> dict[str, Any] | None:
        games = self._hydrate_games([game_id])
        return games[0] if games else None

    def _hydrate_games(self, game_ids: list[int]) -> list[dict[str, Any]]:
        if not game_ids:
            return []
        summaries_by_game_id = self._build_game_summaries(game_ids)
        return [
            summaries_by_game_id[game_id]
            for game_id in game_ids
            if game_id in summaries_by_game_id
        ]

    def get_all_games_summary(
        self,
        player_id: int | None = None,
        season_id: int | None = None,
        page: int | None = None,
        page_size: int | None = None,
    ) -> list[dict[str, Any]]:
        resolved_season_id = get_selected_season(self.repository, season_id)["id"]
        game_ids = self.repository.list_game_ids(
            player_id=player_id,
            season_id=resolved_season_id,
            page=page,
            page_size=page_size,
        )
        return self._hydrate_games(game_ids)

    def _attach_game_registrants(
        self,
        *,
        summaries_by_game_id: dict[int, dict[str, Any]],
        registrants_by_game_id: dict[int, dict[str, Any] | None],
    ) -> None:
        for game_id, summary in summaries_by_game_id.items():
            if game_id in registrants_by_game_id:
                registrant = registrants_by_game_id[game_id]
                summary["registered_by"] = (
                    {
                        **registrant,
                        "username": _display_username(registrant),
                    }
                    if registrant is not None
                    else None
                )

    def _calculate_scores(
        self,
        game_actions: list[dict[str, Any]],
        action_catalog: ActionCatalog,
    ) -> tuple[int, int]:
        red_score = 0
        blue_score = 0

        for action in game_actions:
            red_delta, blue_delta = action_catalog.score_delta(action)
            red_score += red_delta
            blue_score += blue_delta

        return red_score, blue_score

    def _build_processed_actions(
        self,
        game_actions: list[dict[str, Any]],
        player_game_ids: dict[int, int],
        players_initial_position: list[dict[str, Any]],
        action_catalog: ActionCatalog,
    ) -> list[dict[str, Any]]:
        player_positions = {
            player["id"]: {
                "side": player["side"],
                "position": player["position"],
                "player_game_id": player_game_ids[player["id"]],
            }
            for player in players_initial_position
        }

        processed_actions = []
        for action in game_actions:
            action_name = action["name"]
            action_side = action["side"]
            action_position = action["position"]
            offset_time = action["offset_time"]

            if action_name == "swap_players":
                players_on_side = [
                    player_id
                    for player_id, position_info in player_positions.items()
                    if position_info["side"] == action_side
                ]
                first_id, second_id = players_on_side[0], players_on_side[1]
                player_positions[first_id]["position"], player_positions[second_id]["position"] = (
                    player_positions[second_id]["position"],
                    player_positions[first_id]["position"],
                )
                actor_player_id = next(
                    player_id
                    for player_id, position_info in player_positions.items()
                    if position_info["side"] == action_side
                    and position_info["position"] == "attack"
                )
                processed_actions.append(
                    {
                        "offset_time": offset_time,
                        "fk_action_type": action_catalog.require("swap_players").id,
                        "position": None,
                        "fk_player_game": player_positions[actor_player_id]["player_game_id"],
                    }
                )
                continue

            for position_info in player_positions.values():
                if (
                    position_info["side"] == action_side
                    and position_info["position"] == action_position
                ):
                    processed_actions.append(
                        {
                            "offset_time": offset_time,
                            "fk_action_type": action_catalog.require(action_name).id,
                            "position": action_position,
                            "fk_player_game": position_info["player_game_id"],
                        }
                    )
                    break

        return processed_actions

    def _organize_players_by_team(
        self,
        players: list[dict[str, Any]],
        action_frequencies_by_player_game: dict[int, dict[str, dict[str, int]]] | None = None,
        role_usage_by_player_game: dict[int, dict[str, float]] | None = None,
        elo_deltas_by_player: dict[int, float] | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        red_team = []
        blue_team = []

        for player in players:
            is_competitive = bool(player["is_competitive"])
            player_game_id = player["player_game_id"]
            player_data: dict[str, Any] = {
                "player_id": player["player_id"],
                "username": _display_username(player),
                "elo_score": player["elo_score"] if is_competitive else None,
                "initial_position": player.get("initial_position"),
                "role_usage": (role_usage_by_player_game or {}).get(
                    player_game_id,
                    {
                        "attack_share": 0.5,
                        "defense_share": 0.5,
                        "attack_seconds": 0.0,
                        "defense_seconds": 0.0,
                    },
                ),
            }
            if elo_deltas_by_player is not None:
                player_data["elo_delta"] = (
                    elo_deltas_by_player.get(int(player["player_id"]))
                    if is_competitive
                    else None
                )
            if action_frequencies_by_player_game is not None:
                player_data["action_frequencies"] = action_frequencies_by_player_game.get(
                    player_game_id,
                    {},
                )

            if player["side"] == "red":
                red_team.append(player_data)
            else:
                blue_team.append(player_data)

        return {"red_team": red_team, "blue_team": blue_team}

    def _build_position_stats(
        self,
        *,
        game_actions: list[dict[str, Any]],
        player_game_ids: dict[int, int],
        players_initial_position: list[dict[str, Any]],
        game_duration: int,
    ) -> list[dict[str, float | int]]:
        players = [
            {
                "player_game_id": player_game_ids[player["id"]],
                "side": player["side"],
                "initial_position": player["position"],
            }
            for player in players_initial_position
        ]
        role_usage_by_player_game = build_role_usage_by_player_game(
            players=players,
            actions=game_actions,
            duration_seconds=game_duration,
        )
        return [
            {
                "player_game_id": player_game_id,
                "time_in_attack": usage["attack_share"],
                "time_in_defense": usage["defense_share"],
            }
            for player_game_id, usage in role_usage_by_player_game.items()
        ]

    def _build_action_frequency_map(
        self,
        rows: list[dict[str, Any]],
    ) -> dict[str, dict[str, int]]:
        result: dict[str, dict[str, int]] = {}

        for row in rows:
            action_type = row["action_type"]
            position = row["position"]
            count = row["count"]

            if action_type not in result:
                result[action_type] = {"attack": 0, "defense": 0}

            if position:
                result[action_type][position] = count

        return result

    def _build_game_summaries(self, game_ids: list[int]) -> dict[int, dict[str, Any]]:
        summary_rows = self.repository.list_game_summary_player_rows(game_ids)
        if not summary_rows:
            return {}

        action_frequency_rows = self.repository.list_action_frequency_rows_by_game_ids(game_ids)
        action_frequencies_by_player_game = self._build_action_frequency_maps_by_player_game(
            action_frequency_rows
        )
        swap_action_rows = self.repository.list_swap_action_rows_by_game_ids(game_ids)
        role_usage_by_player_game = self._build_role_usage_maps_by_player_game(
            summary_rows=summary_rows,
            swap_action_rows=swap_action_rows,
        )

        summaries_by_game_id: dict[int, dict[str, Any]] = {}
        for row in summary_rows:
            game_id = row["game_id"]
            if game_id not in summaries_by_game_id:
                summaries_by_game_id[game_id] = {
                    "game_id": game_id,
                    "date": row["start_time"],
                    "game_type": row["game_type"],
                    "red_score": row["red_final_score"],
                    "blue_score": row["blue_final_score"],
                    "duration_seconds": row["duration"],
                    "registered_by": (
                        {
                            "id": row["registered_by_player_id"],
                            "username": _display_username(row, "registered_by_username", "registered_by_is_active"),
                            "is_competitive": bool(row.get("registered_by_is_competitive")),
                        }
                        if row.get("registered_by_player_id") is not None
                        else None
                    ),
                    "red_team": [],
                    "blue_team": [],
                }

            player_summary = {
                "player_id": row["player_id"],
                "username": _display_username(row),
                "elo_score": row["elo_score"] if row["is_competitive"] else None,
                "initial_position": row.get("initial_position"),
                "role_usage": role_usage_by_player_game.get(
                    row["player_game_id"],
                    {
                        "attack_share": 0.5,
                        "defense_share": 0.5,
                        "attack_seconds": 0.0,
                        "defense_seconds": 0.0,
                    },
                ),
                "action_frequencies": action_frequencies_by_player_game.get(
                    row["player_game_id"],
                    {},
                ),
            }

            if row["side"] == "red":
                summaries_by_game_id[game_id]["red_team"].append(player_summary)
            else:
                summaries_by_game_id[game_id]["blue_team"].append(player_summary)

        return summaries_by_game_id

    def _build_role_usage_maps_by_player_game(
        self,
        *,
        summary_rows: list[dict[str, Any]],
        swap_action_rows: list[dict[str, Any]],
    ) -> dict[int, dict[str, float]]:
        players_by_game_id: dict[int, list[dict[str, Any]]] = {}
        duration_by_game_id: dict[int, int] = {}
        swaps_by_game_id: dict[int, list[dict[str, Any]]] = {}

        for row in summary_rows:
            game_id = row["game_id"]
            players_by_game_id.setdefault(game_id, []).append(row)
            duration_by_game_id[game_id] = row["duration"]

        for row in swap_action_rows:
            swaps_by_game_id.setdefault(row["game_id"], []).append(row)

        role_usage_by_player_game: dict[int, dict[str, float]] = {}
        for game_id, players in players_by_game_id.items():
            role_usage_by_player_game.update(
                build_role_usage_by_player_game(
                    players=players,
                    actions=swaps_by_game_id.get(game_id, []),
                    duration_seconds=duration_by_game_id.get(game_id, 0),
                )
            )

        return role_usage_by_player_game

    def _build_action_frequency_maps_by_player_game(
        self,
        rows: list[dict[str, Any]],
    ) -> dict[int, dict[str, dict[str, int]]]:
        rows_by_player_game: dict[int, list[dict[str, Any]]] = {}

        for row in rows:
            player_game_id = row["player_game_id"]
            if player_game_id not in rows_by_player_game:
                rows_by_player_game[player_game_id] = []
            rows_by_player_game[player_game_id].append(row)

        return {
            player_game_id: self._build_action_frequency_map(player_rows)
            for player_game_id, player_rows in rows_by_player_game.items()
        }
