"""Admin-triggered backfill schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class BackfillRequest(BaseModel):
    friends: list[int] = Field(..., min_length=1, description="SteamID64s to backfill")
    days: int = Field(default=30, ge=1, le=30, description="Days back (1–30, capped by Valve)")


class BackfillStatus(BaseModel):
    id: str
    started_at: datetime
    finished_at: datetime | None
    friends: list[str]
    days: int
    results: dict[str, int]
    error: str | None


__all__ = ["BackfillRequest", "BackfillStatus"]
