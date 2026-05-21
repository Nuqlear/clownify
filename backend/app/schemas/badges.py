"""Pydantic shapes for the /api/badge-types endpoint."""

from __future__ import annotations

from pydantic import BaseModel


class BadgeRead(BaseModel):
    """Per-badge metadata as exposed to the frontend."""

    key: str  # e.g. "bomberman", "the_renegade"
    label: str  # short human label, e.g. "Bomberman"
    description: str  # one-sentence tooltip
    polarity: str  # "positive" | "lowlight" | "neutral"


class BadgeTypesResponse(BaseModel):
    types: list[BadgeRead]
