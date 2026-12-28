"""League thresholds, match ratings and chronological season replay."""

from __future__ import annotations

from datetime import datetime
from itertools import groupby, pairwise
from math import floor, log
from operator import itemgetter
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.modules.seasons.repository import SeasonRepositoryMixin, SeasonalEloRepositoryMixin


# In promotion order. The web app uses the same thresholds for league badges.
LEAGUE_MIN_ELO = {
    "wooden": 1000,
    "iron": 1050,
    "bronze": 1100,
    "silver": 1200,
    "gold": 1350,
}
DEFAULT_ELO = LEAGUE_MIN_ELO["wooden"]
SEASON_RESET_OFFSET = 5
FIRST_INHERITING_SEASON = 3

# Margins 1–10 follow a logit curve. Margins 11, 12 and 13+ use fixed weights.
_STEP = (0.999 - 0.001) / 9
_PROBABILITIES = [0.001 + i * _STEP for i in range(10)]
MARGIN_WEIGHTS = tuple(log(p / (1 - p)) / 7 for p in _PROBABILITIES) + (1.5, 1.8, 2.1)


def get_elo_league(elo: float) -> str:
    """Match the whole-point rating displayed by Math.round in the web app."""
    rating = max(DEFAULT_ELO, floor(elo + 0.5))
    return next(
        league
        for league, minimum in reversed(LEAGUE_MIN_ELO.items())
        if rating >= minimum
    )


def starting_elo_from_peak(peak_elo: float) -> int:
    """Start just below the entry threshold of the highest league reached."""
    league = get_elo_league(peak_elo)
    if league == "gold":
        # Gold and Silver both reset to the top of Bronze.
        league = "silver"
    return max(DEFAULT_ELO, LEAGUE_MIN_ELO[league] - SEASON_RESET_OFFSET)


def _beginner_bonus(elo: float) -> int:
    """Bonuses use the unrounded rating and include the upper boundary."""
    if elo <= LEAGUE_MIN_ELO["iron"]:
        return 10
    if elo <= LEAGUE_MIN_ELO["bronze"]:
        return 5
    if elo <= LEAGUE_MIN_ELO["silver"]:
        return 3
    return 0


def win_proba(D: float, A: float = 400, B: float = 10) -> float:
    """Expected win probability for a team rated D points above its opponent."""
    return 1 / (1 + B ** (-D / A))


def compute_new_elo(
    player_elo: float,
    teammate_elo: float,
    opponent1_elo: float,
    opponent2_elo: float,
    team_score: int,
    opponent_score: int,
    K: float = 20,
    A: float = 400,
    B: float = 10,
    beta: float = 0.5,
) -> float:
    """Calculate one player's rating from the four pre-match ratings."""
    team_rating = (player_elo + teammate_elo) / 2
    opponent_rating = (opponent1_elo + opponent2_elo) / 2
    expected = win_proba(team_rating - opponent_rating, A=A, B=B)
    result = int(team_score > opponent_score)
    margin = min(abs(team_score - opponent_score), len(MARGIN_WEIGHTS))
    multiplier = 1 + beta * MARGIN_WEIGHTS[margin - 1]
    gain = K * (result - expected) * multiplier
    bonus = _beginner_bonus(player_elo)

    if player_elo < LEAGUE_MIN_ELO["iron"] and gain + bonus < 0:
        return float(player_elo)
    return player_elo + gain + bonus


def elo_predecessors(repository: SeasonRepositoryMixin) -> dict[int, int]:
    """Map inheriting seasons to their predecessors in chronological order."""
    seasons = reversed(repository.list_seasons())
    return {
        current["id"]: previous["id"]
        for number, (previous, current) in enumerate(pairwise(seasons), start=2)
        if number >= FIRST_INHERITING_SEASON
    }


def get_starting_elos(
    repository: SeasonRepositoryMixin, season_id: int, player_ids: list[int]
) -> dict[int, float]:
    previous_id = elo_predecessors(repository).get(season_id)
    if previous_id is None:
        return dict.fromkeys(player_ids, DEFAULT_ELO)

    peaks = repository.get_peak_elos(previous_id, player_ids)
    return {
        player_id: starting_elo_from_peak(peaks.get(player_id, DEFAULT_ELO))
        for player_id in player_ids
    }


def resolve_elos(
    repository: SeasonRepositoryMixin,
    season_id: int,
    player_ids: list[int],
    before: datetime | None = None,
) -> dict[int, float]:
    """Use season starts only for players with no earlier game in this season."""
    ratings = repository.get_latest_elos(season_id, player_ids, before)
    missing = [player_id for player_id in player_ids if player_id not in ratings]
    if missing:
        ratings.update(get_starting_elos(repository, season_id, missing))
    return ratings


def _ratings_after_game(rows: list[dict[str, Any]], ratings: dict[int, float]) -> dict[int, float]:
    """Calculate all four results before changing any player's rating."""
    red = [row["player_id"] for row in rows if row["side"] == "red"]
    blue = [row["player_id"] for row in rows if row["side"] == "blue"]
    red_score = rows[0]["red_final_score"]
    blue_score = rows[0]["blue_final_score"]

    results = {}
    for team, opponents, scored, conceded in (
        (red, blue, red_score, blue_score),
        (blue, red, blue_score, red_score),
    ):
        first, second = team
        opponent1, opponent2 = opponents
        for player, teammate in ((first, second), (second, first)):
            results[player] = compute_new_elo(
                ratings[player], ratings[teammate], ratings[opponent1], ratings[opponent2],
                scored, conceded,
            )
    return results


def build_updated_elo_scores(
    repository: SeasonalEloRepositoryMixin,
    season_id: int,
    from_datetime: datetime,
) -> dict[int, float]:
    """Replay matches from the cutoff and return scores keyed by player_game ID."""
    rows = repository.list_elo_history_rows(from_datetime, season_id)
    if not rows:
        return {}

    player_ids = sorted({row["player_id"] for row in rows})
    ratings = resolve_elos(repository, season_id, player_ids, before=from_datetime)
    updates = {}

    # The repository orders by start time and game ID, keeping each match together.
    for _, game_rows in groupby(rows, key=itemgetter("game_id")):
        game = list(game_rows)
        ratings.update(_ratings_after_game(game, ratings))
        for row in game:
            updates[row["player_game_id"]] = ratings[row["player_id"]]
    return updates


def recalculate_full_season(repository: SeasonalEloRepositoryMixin, season_id: int) -> None:
    """Replay a new or dependent season inside the caller's locked transaction."""
    first_game = repository.get_earliest_game_start_time_in_season(season_id)
    if first_game is not None:
        scores = build_updated_elo_scores(repository, season_id, first_game)
        repository.update_player_game_elo_scores(scores)
