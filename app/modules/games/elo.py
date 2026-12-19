from __future__ import annotations

from datetime import datetime
from math import log
from typing import Any, Protocol


# Score margins 1–10 follow a logit curve. Larger margins use fixed weights.
_STEP = (0.999 - 0.001) / 9
_PROBABILITIES = [0.001 + i * _STEP for i in range(10)]
vect = [log(p / (1 - p)) / 7 for p in _PROBABILITIES] + [1.5, 1.8, 2.1]


def win_proba(D, A=400, B=10):
    return 1 / (1 + B ** (-D / A))


def compute_new_elo(
    player_elo,
    teammate_elo,
    opponent1_elo,
    opponent2_elo,
    team_score,
    opponent_score,
    K=20,
    A=400,
    B=10,
    beta=1 / 2,
):
    elo_team = (player_elo + teammate_elo) / 2
    elo_op_team = (opponent1_elo + opponent2_elo) / 2
    elo_diff = elo_team - elo_op_team
    won = int(team_score > opponent_score)
    margin = min(abs(team_score - opponent_score), len(vect))
    elo_gain = K * (won - win_proba(elo_diff, A=A, B=B)) * (1 + beta * vect[margin - 1])

    if player_elo > 1200:
        bonus = 0
    elif player_elo > 1100:
        bonus = 3
    elif player_elo > 1050:
        bonus = 5
    else:
        bonus = 10

    if elo_gain + bonus < 0 and player_elo < 1050:
        return float(player_elo)

    return player_elo + elo_gain + bonus


class EloRepository(Protocol):
    def list_elo_history_rows(
        self,
        from_datetime: datetime,
        season_id: int,
    ) -> list[dict[str, Any]]: ...

    def get_latest_elo(
        self,
        player_id: int,
        from_datetime: datetime,
        season_id: int,
    ) -> float: ...


def build_updated_elo_scores(
    repository: EloRepository,
    season_id: int,
    from_datetime: datetime,
) -> dict[int, float]:
    dirty_history = _build_dirty_history(
        repository.list_elo_history_rows(from_datetime, season_id)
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
                player_elos[player_id] = repository.get_latest_elo(
                    player_id=player_id,
                    from_datetime=from_datetime,
                    season_id=season_id,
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
                updated_elo_scores[player_games[player_id]] = new_elo
                player_current_elo[player_id] = new_elo

    return updated_elo_scores


def _build_dirty_history(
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
