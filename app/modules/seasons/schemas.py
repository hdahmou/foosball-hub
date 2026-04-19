from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class SeasonCreateRequest(BaseModel):
    start_date: date


class SeasonResponse(BaseModel):
    id: int
    start_date: date
    end_date: date | None
