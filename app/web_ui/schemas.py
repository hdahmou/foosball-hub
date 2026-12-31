from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.games.encoder import STRICT_GAME_TYPE_ID, encode_game_message
from app.web_ui.presenters import safe_datetime


class WebLoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class WebSetupRequest(BaseModel):
    admin_token: str = Field(min_length=1)
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=6)


class WebCompetitiveRequest(BaseModel):
    is_competitive: bool


class WebPasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=6)


class BalanceRequest(BaseModel):
    player_ids: list[int] = Field(min_length=4, max_length=4)

    @field_validator("player_ids")
    @classmethod
    def require_four_unique_players(cls, value: list[int]) -> list[int]:
        if len(set(value)) != 4:
            raise ValueError("Choose four different players")
        return value


class LiveActionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    side: Literal["red", "blue"]
    position: Literal["attack", "defense"] | None = None
    offset_time: int = Field(ge=0, le=4095)


class LiveGameRequest(BaseModel):
    red_attack_id: int
    red_defense_id: int
    blue_attack_id: int
    blue_defense_id: int
    game_type: Literal[0, 1]
    started_at: datetime | None = None
    duration_seconds: int = Field(ge=0, le=4095)
    actions: list[LiveActionRequest] = Field(min_length=1)

    @field_validator("blue_defense_id")
    @classmethod
    def require_unique_positions(cls, value: int, info) -> int:
        values = dict(info.data)
        player_ids = [
            values.get("red_attack_id"),
            values.get("red_defense_id"),
            values.get("blue_attack_id"),
            value,
        ]
        if len(set(player_ids)) != 4:
            raise ValueError("The four positions must contain four different players")
        return value

    def encode(self) -> str:
        return encode_game_message(
            start_time=safe_datetime(self.started_at),
            red_attack_id=self.red_attack_id,
            red_defense_id=self.red_defense_id,
            blue_attack_id=self.blue_attack_id,
            blue_defense_id=self.blue_defense_id,
            game_type=self.game_type,
            actions=[action.model_dump() for action in self.actions],
            duration_seconds=self.duration_seconds,
        )


class StandardTeamRequest(BaseModel):
    attack: int
    defense: int


class StandardTeamsRequest(BaseModel):
    red: StandardTeamRequest
    blue: StandardTeamRequest


class StandardActionRequest(BaseModel):
    type: str = Field(min_length=1, max_length=255)
    side: Literal["red", "blue"]
    position: Literal["attack", "defense"] | None = None
    player_id: int | None = None
    offset_seconds: int = Field(ge=0, le=4095)


class StandardGameRequest(BaseModel):
    started_at: datetime | None = None
    game_type: Literal["free", "strict", 0, 1]
    duration_seconds: int = Field(ge=0, le=4095)
    teams: StandardTeamsRequest
    actions: list[StandardActionRequest] = Field(min_length=1)

    @model_validator(mode="after")
    def require_unique_players(self) -> "StandardGameRequest":
        player_ids = [
            self.teams.red.attack,
            self.teams.red.defense,
            self.teams.blue.attack,
            self.teams.blue.defense,
        ]
        if len(set(player_ids)) != 4:
            raise ValueError("The four positions must contain four different players")
        return self

    def to_live_game(self) -> LiveGameRequest:
        strict = self.game_type in {STRICT_GAME_TYPE_ID, "strict"}
        actions = [
            LiveActionRequest(
                name=action.type,
                side=action.side,
                position=None if action.type == "swap_players" else action.position,
                offset_time=action.offset_seconds,
            )
            for action in self.actions
        ]
        return LiveGameRequest(
            red_attack_id=self.teams.red.attack,
            red_defense_id=self.teams.red.defense,
            blue_attack_id=self.teams.blue.attack,
            blue_defense_id=self.teams.blue.defense,
            game_type=STRICT_GAME_TYPE_ID if strict else 0,
            started_at=self.started_at,
            duration_seconds=self.duration_seconds,
            actions=actions,
        )
