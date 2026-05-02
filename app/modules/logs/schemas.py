from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class TelemetryClientInfo(BaseModel):
    session_id: str | None = Field(default=None, max_length=96)
    page_view_id: str | None = Field(default=None, max_length=96)
    route: str | None = Field(default=None, max_length=160)
    viewport_width: int | None = Field(default=None, ge=0, le=10000)
    viewport_height: int | None = Field(default=None, ge=0, le=10000)
    language: str | None = Field(default=None, max_length=64)
    timezone: str | None = Field(default=None, max_length=96)
    referrer: str | None = Field(default=None, max_length=500)


class TelemetryEventRequest(BaseModel):
    """Structured first-party product telemetry event.

    The client sends intent-level events such as stats.profile_view or
    record.save_success. The database stores the signed-in user id separately
    from sanitized event properties, so events like profile views can record
    which player profile was opened without storing raw names or credentials.
    """

    name: str = Field(min_length=3, max_length=96)
    occurred_at: datetime | None = None
    route: str | None = Field(default=None, max_length=160)
    page: str | None = Field(default=None, max_length=180)
    session_id: str | None = Field(default=None, max_length=96)
    page_view_id: str | None = Field(default=None, max_length=96)
    properties: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def validate_event_name(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not normalized:
            raise ValueError("Event name is required")
        allowed_chars = set("abcdefghijklmnopqrstuvwxyz0123456789._-")
        if any(char not in allowed_chars for char in normalized):
            raise ValueError("Event name may only contain letters, numbers, dot, dash, and underscore")
        if normalized.startswith(".") or normalized.endswith(".") or ".." in normalized:
            raise ValueError("Event name must be namespace-like, for example stats.profile_view")
        return normalized


class TelemetryBatchRequest(BaseModel):
    events: list[TelemetryEventRequest] = Field(min_length=1, max_length=50)
    client: TelemetryClientInfo | None = None
    sent_at: datetime | None = None
