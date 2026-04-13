from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

from psycopg2.pool import SimpleConnectionPool

from app.modules.cache.service import Service as CacheService
from app.modules.games.elo import compute_new_elo
from app.modules.games.errors import InvalidMessageError, NotFoundError
from app.modules.games.parser import parse_game_string
from app.modules.games.repository import Repository


class Service:
    def __init__(self, db_pool: SimpleConnectionPool):
        self.repository = Repository(db_pool)
        self.cache_service = CacheService(db_pool)

    def close(self) -> None:
        self.repository.close()
        self.cache_service.close()

    def add_game(self, b64_message: str) -> int:
        lock_acquired = False

        try:
            self.repository.acquire_advisory_lock()
            lock_acquired = True

            message_id = self.repository.insert_user_message(b64_message)
            parsed_game = parse_game_string(b64_message=b64_message)
            game_actions = parsed_game["game_actions"]

            if not game_actions:
                raise InvalidMessageError("Game message does not contain any actions")

            action_types = self.repository.load_action_types()
            red_score, blue_score = self._calculate_scores(game_actions, action_types)
            game_date = parsed_game["game_date"]

            game_id = self.repository.insert_game_entry(
                game_type=parsed_game["game_type"],
                game_date=game_date,
                red_score=red_score,
                blue_score=blue_score,
                game_duration=game_actions[-1]["offset_time"],
            )
            player_game_ids = self.repository.insert_player_game_entries(
                game_id=game_id,
                players_initial_position=parsed_game["players_initial_position"],
            )
            actions, in_team_position_time = self._build_processed_actions_and_position_history(
                game_actions=game_actions,
                player_game_ids=player_game_ids,
                players_initial_position=parsed_game["players_initial_position"],
                action_types=action_types,
            )
            self.repository.insert_actions(actions)
            self.repository.update_player_game_position_times(
                self._build_position_stats(in_team_position_time)
            )
            self.repository.link_user_message_to_game(message_id=message_id, game_id=game_id)

            updated_elo_scores = self._get_updated_elo_scores(game_date)
            self.repository.update_player_game_elo_scores(updated_elo_scores)
            self.repository.commit()

            self._invalidate_cache_from_date(game_date)
            return game_id
        except Exception:
            self.repository.rollback()
            raise
        finally:
            if lock_acquired:
                try:
                    self.repository.release_advisory_lock()
                    self.repository.commit()
                except Exception:
                    self.repository.rollback()

    def delete_game(self, game_id: int) -> None:
        game_date = self.repository.get_game_start_time(game_id)
        if game_date is None:
            raise NotFoundError("Game not found")

        try:
            self.repository.delete_game(game_id)
            self.repository.unlink_messages_for_game(game_id)
            updated_elo_scores = self._get_updated_elo_scores(game_date)
            self.repository.update_player_game_elo_scores(updated_elo_scores)
            self.repository.commit()
            self._invalidate_cache_from_date(game_date)
        except Exception:
            self.repository.rollback()
            raise

    def get_game_timeline(self, game_id: int) -> dict[str, Any] | None:
        game_info = self.repository.get_game_basic_info(game_id)
        if not game_info:
            return None

        players = self.repository.get_players_by_game(game_id)
        teams = self._organize_players_by_team(players)
        actions = self.repository.get_game_actions(game_id)

        timeline = []
        for action in actions:
            timeline.append(
                {
                    "time": action["offset_time"],
                    "action_type": action["action_type"],
                    "player_username": action["username"],
                    "side": action["side"],
                    "position": action["position"] or "",
                }
            )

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

    def get_game_summary(self, game_id: int) -> dict[str, Any] | None:
        cached_summary = self.cache_service.get_cached_game_summary(game_id)
        if cached_summary is not None:
            return cached_summary

        game_info = self.repository.get_game_basic_info(game_id)
        if not game_info:
            return None

        players = self.repository.get_players_by_game(game_id)
        teams = self._organize_players_by_team(players, include_action_frequencies=True)
        summary = {
            "game_id": game_info["id"],
            "date": game_info["start_time"],
            "game_type": game_info["game_type"],
            "red_score": game_info["red_final_score"],
            "blue_score": game_info["blue_final_score"],
            "duration_seconds": game_info["duration"],
            "red_team": teams["red_team"],
            "blue_team": teams["blue_team"],
        }

        try:
            self.cache_service.store_game_summary(game_id, summary)
        except Exception:
            pass

        return summary

    def get_all_games_summary(
        self,
        player_id: int | None = None,
        page: int | None = None,
        page_size: int | None = None,
    ) -> list[dict[str, Any]]:
        game_ids = self.repository.list_game_ids(
            player_id=player_id,
            page=page,
            page_size=page_size,
        )
        if not game_ids:
            return []

        summaries_by_game_id = self.cache_service.get_cached_game_summaries(game_ids)
        missing_game_ids = [
            game_id for game_id in game_ids if game_id not in summaries_by_game_id
        ]

        if missing_game_ids:
            built_summaries = self._build_game_summaries(missing_game_ids)
            summaries_by_game_id.update(built_summaries)

            if built_summaries:
                try:
                    self.cache_service.store_game_summaries(built_summaries)
                except Exception:
                    pass

        return [
            summaries_by_game_id[game_id]
            for game_id in game_ids
            if game_id in summaries_by_game_id
        ]

    def list_game_ids(self) -> list[int]:
        return self.repository.list_game_ids()

    def _calculate_scores(
        self,
        game_actions: list[dict[str, Any]],
        action_types: dict[str, dict[str, Any]],
    ) -> tuple[int, int]:
        red_score = 0
        blue_score = 0

        for action in game_actions:
            action_name = action["name"]
            action_side = action["side"]
            actor_impact = action_types[action_name]["actor_impact"]
            other_impact = action_types[action_name]["other_impact"]

            red_score += actor_impact if action_side == "red" else other_impact
            blue_score += other_impact if action_side == "red" else actor_impact

        return red_score, blue_score

    def _build_processed_actions_and_position_history(
        self,
        game_actions: list[dict[str, Any]],
        player_game_ids: dict[int, int],
        players_initial_position: list[dict[str, Any]],
        action_types: dict[str, dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], dict[int, list[str]]]:
        player_positions = {}
        for player in players_initial_position:
            player_id = player["id"]
            player_positions[player_id] = {
                "side": player["side"],
                "position": player["position"],
                "player_game_id": player_game_ids[player_id],
            }

        processed_actions = []
        in_team_position_time = {
            player_game_id: [] for player_game_id in player_game_ids.values()
        }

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

                first_position = player_positions[players_on_side[0]]["position"]
                second_position = player_positions[players_on_side[1]]["position"]
                player_positions[players_on_side[0]]["position"] = second_position
                player_positions[players_on_side[1]]["position"] = first_position

                actor_player_id = next(
                    player_id
                    for player_id, position_info in player_positions.items()
                    if position_info["side"] == action_side
                    and position_info["position"] == "attack"
                )
                processed_actions.append(
                    {
                        "offset_time": offset_time,
                        "fk_action_type": action_types["swap_players"]["id"],
                        "position": None,
                        "fk_player_game": player_positions[actor_player_id]["player_game_id"],
                    }
                )
                continue

            for player_id, position_info in player_positions.items():
                if (
                    position_info["side"] == action_side
                    and position_info["position"] == action_position
                ):
                    processed_actions.append(
                        {
                            "offset_time": offset_time,
                            "fk_action_type": action_types[action_name]["id"],
                            "position": action_position,
                            "fk_player_game": position_info["player_game_id"],
                        }
                    )
                    break

            for position_info in player_positions.values():
                player_game_id = position_info["player_game_id"]
                in_team_position_time[player_game_id].append(position_info["position"])

        return processed_actions, in_team_position_time

    def _organize_players_by_team(
        self,
        players: list[dict[str, Any]],
        include_action_frequencies: bool = False,
    ) -> dict[str, list[dict[str, Any]]]:
        red_team = []
        blue_team = []

        for player in players:
            player_data = {
                "player_id": player["player_id"],
                "username": player["username"],
                "elo_score": player["elo_score"] if player["is_competitive"] else None,
                "time_in_attack": player["time_in_attack"],
            }

            if include_action_frequencies:
                player_data["action_frequencies"] = self._build_action_frequency_map(
                    self.repository.list_player_action_frequency_rows(player["player_game_id"])
                )

            if player["side"] == "red":
                red_team.append(player_data)
            else:
                blue_team.append(player_data)

        return {"red_team": red_team, "blue_team": blue_team}

    def _get_updated_elo_scores(self, from_datetime: datetime) -> dict[int, float]:
        dirty_history = self._build_dirty_history(
            self.repository.list_elo_history_rows(from_datetime)
        )
        updated_elo_scores: dict[int, float] = {}
        player_current_elo: dict[int, float] = {}

        for _, game_data in sorted(dirty_history.items(), key=lambda item: item[1]["time"]):
            red_team = game_data["red_team"]
            blue_team = game_data["blue_team"]
            player_games = game_data["player_games"]

            player_elos = {}
            for player_id in red_team + blue_team:
                if player_id in player_current_elo:
                    player_elos[player_id] = player_current_elo[player_id]
                else:
                    player_elos[player_id] = self.repository.get_latest_elo(
                        player_id,
                        from_datetime,
                    )

            teams_data = [
                {
                    "team": red_team,
                    "score": game_data["red_score"],
                    "opponent_team": blue_team,
                    "opponent_score": game_data["blue_score"],
                },
                {
                    "team": blue_team,
                    "score": game_data["blue_score"],
                    "opponent_team": red_team,
                    "opponent_score": game_data["red_score"],
                },
            ]

            for team_info in teams_data:
                team = team_info["team"]
                score = team_info["score"]
                opponent_team = team_info["opponent_team"]
                opponent_score = team_info["opponent_score"]

                for player_id in team:
                    teammate_id = [team_member for team_member in team if team_member != player_id][0]
                    new_elo = compute_new_elo(
                        player_elos[player_id],
                        player_elos[teammate_id],
                        player_elos[opponent_team[0]],
                        player_elos[opponent_team[1]],
                        score,
                        opponent_score,
                    )
                    new_elo = float(new_elo)
                    updated_elo_scores[player_games[player_id]] = new_elo
                    player_current_elo[player_id] = new_elo

        return updated_elo_scores

    def _invalidate_cache_from_date(self, from_date: datetime) -> None:
        try:
            self.cache_service.invalidate_cache_from_date(from_date)
        except Exception:
            pass

    def _build_position_stats(
        self,
        in_team_position_time: dict[int, list[str]],
    ) -> list[dict[str, float | int]]:
        position_stats = []

        for player_game_id, positions in in_team_position_time.items():
            total_positions = len(positions)
            position_counter = Counter(positions)
            position_stats.append(
                {
                    "player_game_id": player_game_id,
                    "time_in_attack": position_counter.get("attack", 0) / total_positions,
                    "time_in_defense": position_counter.get("defense", 0) / total_positions,
                }
            )

        return position_stats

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
                    "red_team": [],
                    "blue_team": [],
                }

            player_summary = {
                "player_id": row["player_id"],
                "username": row["username"],
                "elo_score": row["elo_score"] if row["is_competitive"] else None,
                "time_in_attack": row["time_in_attack"],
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

    def _build_dirty_history(
        self,
        rows: list[dict[str, Any]],
    ) -> dict[int, dict[str, Any]]:
        dirty_history: dict[int, dict[str, Any]] = {}

        for row in rows:
            game_id = row["game_id"]

            if game_id not in dirty_history:
                dirty_history[game_id] = {
                    "time": row["start_time"],
                    "red_score": row["red_final_score"],
                    "blue_score": row["blue_final_score"],
                    "red_team": [],
                    "blue_team": [],
                    "player_games": {},
                }

            if row["side"] == "red":
                dirty_history[game_id]["red_team"].append(row["player_id"])
            else:
                dirty_history[game_id]["blue_team"].append(row["player_id"])

            dirty_history[game_id]["player_games"][row["player_id"]] = row["player_game_id"]

        return dirty_history
