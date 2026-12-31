"""Seasonal achievement catalog and deterministic match-history evaluators."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any


BLITZ_MAX_DURATION_SECONDS = 180
GAMELLE_ACTION_NAMES = ("gamelle", "lob_gamelle", "gamelle_lob")


@dataclass(frozen=True)
class PlayerSeasonGame:
    game_id: int
    start_time: datetime
    game_type: str
    duration_seconds: int
    won: bool
    gamelle_count: int


@dataclass(frozen=True)
class EvaluationResult:
    unlocked: bool
    game_id: int | None
    unlocked_at: datetime | None
    progress: int | None = None
    target: int | None = None


Evaluator = Callable[[list[PlayerSeasonGame]], EvaluationResult]


@dataclass(frozen=True)
class AchievementSpec:
    key: str
    title: str
    description: str
    icon: str
    evaluate: Evaluator
    target: int | None = None
    one_game: bool = False  # earned in a single game, not over several
    clear_title: bool = False  # the title says it all, the description would only repeat it


def _eval_wins_threshold(target: int, *, show_progress: bool) -> Evaluator:
    def evaluator(games: list[PlayerSeasonGame]) -> EvaluationResult:
        wins = 0
        unlock_game: PlayerSeasonGame | None = None
        for game in games:
            if game.won:
                wins += 1
                if unlock_game is None and wins >= target:
                    unlock_game = game
        return EvaluationResult(
            unlocked=unlock_game is not None,
            game_id=unlock_game.game_id if unlock_game else None,
            unlocked_at=unlock_game.start_time if unlock_game else None,
            progress=min(wins, target) if show_progress else None,
            target=target if show_progress else None,
        )

    return evaluator


def _eval_streak(target: int, *, winning: bool) -> Evaluator:
    def evaluator(games: list[PlayerSeasonGame]) -> EvaluationResult:
        streak = 0
        best = 0
        unlock_game: PlayerSeasonGame | None = None
        for game in games:
            if game.won is winning:
                streak += 1
                if streak > best:
                    best = streak
                if unlock_game is None and streak >= target:
                    unlock_game = game
            else:
                streak = 0
        return EvaluationResult(
            unlocked=unlock_game is not None,
            game_id=unlock_game.game_id if unlock_game else None,
            unlocked_at=unlock_game.start_time if unlock_game else None,
            progress=min(best, target),
            target=target,
        )

    return evaluator


def _eval_blitz(games: list[PlayerSeasonGame]) -> EvaluationResult:
    unlock_game = next(
        (
            game
            for game in games
            if game.won
            and game.game_type == "strict"
            and 0 < game.duration_seconds < BLITZ_MAX_DURATION_SECONDS
        ),
        None,
    )
    return EvaluationResult(
        unlocked=unlock_game is not None,
        game_id=unlock_game.game_id if unlock_game else None,
        unlocked_at=unlock_game.start_time if unlock_game else None,
    )


def _eval_gamelles_in_game(target: int) -> Evaluator:
    def evaluator(games: list[PlayerSeasonGame]) -> EvaluationResult:
        best = 0
        unlock_game: PlayerSeasonGame | None = None
        for game in games:
            if game.gamelle_count > best:
                best = game.gamelle_count
            if unlock_game is None and game.gamelle_count >= target:
                unlock_game = game
        return EvaluationResult(
            unlocked=unlock_game is not None,
            game_id=unlock_game.game_id if unlock_game else None,
            unlocked_at=unlock_game.start_time if unlock_game else None,
            progress=min(best, target),
            target=target,
        )

    return evaluator


ACHIEVEMENT_CATALOG: tuple[AchievementSpec, ...] = (
    AchievementSpec(
        key="first_win",
        title="First Win",
        description="Win your first game of the season",
        icon="first_win",
        one_game=True,
        clear_title=True,
        evaluate=_eval_wins_threshold(1, show_progress=False),
    ),
    AchievementSpec(
        key="wins_100",
        title="100 Wins",
        description="Win 100 games in a season",
        icon="wins_100",
        clear_title=True,
        target=100,
        evaluate=_eval_wins_threshold(100, show_progress=True),
    ),
    AchievementSpec(
        key="win_streak_10",
        title="10 in a Row",
        description="Win 10 consecutive games",
        icon="win_streak_10",
        target=10,
        evaluate=_eval_streak(10, winning=True),
    ),
    AchievementSpec(
        key="loss_streak_10",
        title="Cold Streak",
        description="Lose 10 consecutive games",
        icon="loss_streak_10",
        target=10,
        evaluate=_eval_streak(10, winning=False),
    ),
    AchievementSpec(
        key="blitz",
        title="Blitz",
        description="Win a strict game in under 3 minutes",
        icon="blitz",
        one_game=True,
        evaluate=_eval_blitz,
    ),
    AchievementSpec(
        key="gamelles_3_game",
        title="Gamelle Hat-Trick",
        description="Score 3 gamelles in a single game",
        icon="gamelles_3_game",
        one_game=True,
        target=3,
        evaluate=_eval_gamelles_in_game(3),
    ),
)

ACHIEVEMENTS_BY_KEY: dict[str, AchievementSpec] = {
    spec.key: spec for spec in ACHIEVEMENT_CATALOG
}


def evaluate_player_season(
    games: list[PlayerSeasonGame],
) -> dict[str, EvaluationResult]:
    """Evaluate every catalog achievement for one player's chronological season games."""
    return {spec.key: spec.evaluate(games) for spec in ACHIEVEMENT_CATALOG}


def serialize_achievement(
    spec: AchievementSpec,
    evaluation: EvaluationResult,
    *,
    stored_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    unlocked = stored_row is not None if stored_row is not None else evaluation.unlocked
    unlocked_at = stored_row["unlocked_at"] if stored_row is not None else evaluation.unlocked_at
    game_id = stored_row["fk_game"] if stored_row is not None else evaluation.game_id
    return {
        "key": spec.key,
        "title": spec.title,
        "description": spec.description,
        "icon": spec.icon,
        "one_game": spec.one_game,
        "clear_title": spec.clear_title,
        "unlocked": unlocked,
        "unlocked_at": unlocked_at,
        "game_id": game_id,
        "progress": evaluation.progress,
        "target": evaluation.target,
    }
