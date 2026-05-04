from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class AddGameRequest(BaseModel):
    b64_message: str


class GameCreatedResponse(BaseModel):
    game_id: int


class MessageResponse(BaseModel):
    message: str


class TimelineActionResponse(BaseModel):
    time: int
    action_type: str
    player_id: int | None = None
    player_username: str
    side: str
    position: str
    positions: dict[str, dict[str, dict | None]] | None = None


class GamePlayerResponse(BaseModel):
    player_id: int
    username: str
    elo_score: float | None = None
    initial_position: str | None = None
    role_usage: dict[str, float]
    action_frequencies: dict[str, dict[str, int]] | None = None


class GameTimelineResponse(BaseModel):
    game_id: int
    start_time: datetime
    game_type: str
    final_score_red: int
    final_score_blue: int
    red_team: list[GamePlayerResponse]
    blue_team: list[GamePlayerResponse]
    timeline: list[TimelineActionResponse]


class GameSummaryResponse(BaseModel):
    game_id: int
    date: datetime
    game_type: str
    red_score: int
    blue_score: int
    duration_seconds: int
    red_team: list[GamePlayerResponse]
    blue_team: list[GamePlayerResponse]
