from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class UserLogin(BaseModel):
    username: str
    password: str


class PlayerRegistration(BaseModel):
    username: str
    is_competitive: bool
    password: str
    is_admin: bool = False


class PasswordUpdate(BaseModel):
    id: int
    current_password: str
    new_password: str


class CompetitiveStatusUpdate(BaseModel):
    id: int
    is_competitive: bool


class MessageResponse(BaseModel):
    message: str


class PasswordResetResponse(BaseModel):
    message: str
    qr_code_content: str


class PlayerQrIdResponse(BaseModel):
    qr_id: str


class PlayerRegistrationResponse(BaseModel):
    message: str
    id: int


class PlayerLoginResponse(BaseModel):
    id: int
    username: str
    is_competitive: bool
    is_admin: bool = False


class PlayerListResponse(BaseModel):
    id: int
    username: str


class CompetitivePlayerResponse(BaseModel):
    player_id: int
    username: str
    elo_score: float


class PlayerProfileResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "player": {
                    "id": 12,
                    "username": "alice",
                    "is_competitive": True,
                    "is_admin": False,
                },
                "ranking": {
                    "rank": 3,
                    "elo": 1087.5,
                    "elo_history": [1000.0, 1012.4, 1030.1, 1087.5],
                },
                "record": {
                    "wins": 8,
                    "losses": 5,
                },
                "partners": {
                    "most_played": {
                        "player": {"id": 7, "username": "bob"},
                        "match_count": 6,
                        "win_rate": 0.67,
                    },
                    "best": {
                        "player": {"id": 9, "username": "carol"},
                        "match_count": 3,
                        "win_rate": 1.0,
                    },
                    "worst": {
                        "player": {"id": 4, "username": "dave"},
                        "match_count": 4,
                        "win_rate": 0.25,
                    },
                },
                "opponents": {
                    "most_played": {
                        "player": {"id": 15, "username": "erin"},
                        "match_count": 7,
                        "win_rate": 0.57,
                    },
                    "best": {
                        "player": {"id": 18, "username": "frank"},
                        "match_count": 2,
                        "win_rate": 1.0,
                    },
                    "worst": {
                        "player": {"id": 3, "username": "gina"},
                        "match_count": 5,
                        "win_rate": 0.2,
                    },
                },
                "metrics": {
                    "role_usage": {
                        "attack_share": 0.61,
                        "defense_share": 0.39,
                        "attack_seconds": 1820,
                        "defense_seconds": 1160,
                    },
                    "role_performance": {
                        "best_role": {
                            "role": "attack",
                            "games": 4,
                            "wins": 4,
                            "losses": 0,
                            "win_rate": 1.0,
                        },
                        "by_role": [],
                    },
                },
            }
        }
    )

    player: dict[str, Any] = Field(
        ...,
        description="Target player identity. Expected keys: id, username, is_competitive, is_admin.",
    )
    ranking: dict[str, Any] = Field(
        ...,
        description="Ranking block. Expected keys: rank, elo, elo_history.",
    )
    record: dict[str, Any] = Field(
        ...,
        description="Win/loss summary. Expected keys: wins, losses.",
    )
    partners: dict[str, Any] = Field(
        ...,
        description=(
            "Partner stats. Expected keys: most_played, best, worst. "
            "Each value contains player, match_count, and win_rate."
        ),
    )
    opponents: dict[str, Any] = Field(
        ...,
        description=(
            "Opponent stats. Expected keys: most_played, best, worst. "
            "Each value contains player, match_count, and win_rate."
        ),
    )
    metrics: dict[str, Any] = Field(
        ...,
        description=(
            "Additional metrics. Expected keys include role_usage, current_elo, "
            "role_performance, and longest_win_streak."
        ),
    )
    games: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Paginated-by-client match log rows for this player in the selected season.",
    )
