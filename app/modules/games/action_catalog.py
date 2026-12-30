from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

import psycopg2.extras
from psycopg2.pool import ThreadedConnectionPool

from app.db.pool import db_connection
from app.modules.games.encoder import (
    MAX_TWO_DIGIT_VALUE,
    MIN_COMPLETED_SCORE,
    mapped_action_names,
)
from app.modules.games.errors import InvalidMessageError


SCORING_POSITIONS = {"attack", "defense"}


@dataclass(frozen=True)
class ActionType:
    id: int
    name: str
    actor_impact: int
    other_impact: int

    @property
    def is_scoring(self) -> bool:
        return bool(self.actor_impact or self.other_impact)

    @property
    def is_positive_goal(self) -> bool:
        return self.actor_impact > 0 or self.other_impact < 0

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").capitalize()

    @property
    def short(self) -> str:
        return _impact_summary(self.actor_impact, self.other_impact)

    @property
    def detail(self) -> str:
        return f"Score impact {self.short}"

    def to_web_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "label": self.label,
            "short": self.short,
            "detail": self.detail,
            "actor": self.actor_impact,
            "other": self.other_impact,
            "is_scoring": self.is_scoring,
        }


class ActionCatalog:
    def __init__(self, action_types: list[ActionType]):
        if not action_types:
            raise RuntimeError("Action type catalog is empty")

        by_name: dict[str, ActionType] = {}
        for action_type in action_types:
            if action_type.name in by_name:
                raise RuntimeError(f"Duplicate action type name: {action_type.name}")
            by_name[action_type.name] = action_type

        self.ordered: tuple[ActionType, ...] = tuple(action_types)
        self.by_name: Mapping[str, ActionType] = MappingProxyType(by_name)
        self.scoring_names = frozenset(
            action_type.name for action_type in action_types if action_type.is_scoring
        )

    def require(self, name: str) -> ActionType:
        try:
            return self.by_name[name]
        except KeyError:
            raise InvalidMessageError(f"Unknown action type: {name}")

    def score_delta(self, action: Mapping[str, Any]) -> tuple[int, int]:
        action_type = self.require(str(action.get("name") or ""))
        side = str(action.get("side") or "")
        if side == "red":
            return action_type.actor_impact, action_type.other_impact
        if side == "blue":
            return action_type.other_impact, action_type.actor_impact
        raise InvalidMessageError(f"Unknown action side: {side}")

    def validate_live_actions(self, *, game_type: int, actions: list[dict[str, Any]]) -> None:
        if not actions:
            raise InvalidMessageError("Game message does not contain any actions")

        if not any(str(action.get("name") or "") in self.scoring_names for action in actions):
            raise InvalidMessageError("A game must contain at least one scoring action")

        previous_offset = -1
        red_score = 0
        blue_score = 0

        for action in actions:
            try:
                offset_time = int(action.get("offset_time", action.get("time")))
            except (TypeError, ValueError):
                raise InvalidMessageError("Every action needs a valid offset time")

            if offset_time < 0 or offset_time > MAX_TWO_DIGIT_VALUE:
                raise InvalidMessageError("Action time is outside the supported compact range")
            if offset_time < previous_offset:
                raise InvalidMessageError("Actions must be ordered by increasing time")
            previous_offset = offset_time

            action_type = self.require(str(action.get("name") or ""))
            if action_type.is_scoring and action.get("position") not in SCORING_POSITIONS:
                raise InvalidMessageError("Scoring actions require a position")

            red_delta, blue_delta = self.score_delta(action)
            red_score += red_delta
            blue_score += blue_delta

        if red_score == blue_score:
            raise InvalidMessageError("A game cannot be saved as a draw")
        if max(red_score, blue_score) < MIN_COMPLETED_SCORE:
            raise InvalidMessageError("A game can only be saved once a side reaches at least 10")

    def to_web_payload(self) -> dict[str, Any]:
        return {"action_types": [action_type.to_web_dict() for action_type in self.ordered]}


def load_action_catalog(db_pool: ThreadedConnectionPool) -> ActionCatalog:
    with (
        db_connection(db_pool) as conn,
        conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor,
    ):
        cursor.execute(
            """
            SELECT id, name, actor_team_score_impact, other_team_score_impact
            FROM action_type
            ORDER BY id
            """
        )
        action_types = [
            ActionType(
                id=int(row["id"]),
                name=str(row["name"]),
                actor_impact=int(row["actor_team_score_impact"]),
                other_impact=int(row["other_team_score_impact"]),
            )
            for row in cursor.fetchall()
        ]

    catalog = ActionCatalog(action_types)
    _assert_compact_mapping_matches_catalog(catalog)
    return catalog


def _assert_compact_mapping_matches_catalog(catalog: ActionCatalog) -> None:
    mapped_names = mapped_action_names()
    db_names = set(catalog.by_name)
    missing_in_db = sorted(mapped_names - db_names)
    missing_in_mapping = sorted(db_names - mapped_names)

    if missing_in_db or missing_in_mapping:
        details = []
        if missing_in_db:
            details.append(f"missing in action_type: {', '.join(missing_in_db)}")
        if missing_in_mapping:
            details.append(f"missing in compact mapping: {', '.join(missing_in_mapping)}")
        raise RuntimeError(f"Action type catalog does not match compact mapping ({'; '.join(details)})")


def _signed(value: int) -> str:
    return f"+{value}" if value > 0 else str(value)


def _impact_summary(actor: int, other: int) -> str:
    parts = []
    if actor:
        parts.append(_signed(actor))
    if other:
        parts.append(f"{_signed(other)} other")
    return " / ".join(parts) if parts else "0"
