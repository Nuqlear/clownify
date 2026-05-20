"""Pydantic shapes for the /api/highlight-types endpoint."""

from __future__ import annotations

from pydantic import BaseModel


class HighlightTypeRead(BaseModel):
    """Per-type metadata as exposed to the frontend."""

    key: str  # e.g. "ace", "self_kill_grenade"
    label: str  # short human label, e.g. "Ace"
    description: str  # one-sentence "what does this mean" tooltip
    polarity: str  # "positive" | "lowlight" | "neutral"
    base_score: int  # un-weighted score before context multiplier


class HighlightTypesResponse(BaseModel):
    types: list[HighlightTypeRead]
