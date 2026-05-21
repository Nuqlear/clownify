"""``badges`` package — player badge types, rules, and computation."""

from __future__ import annotations

from app.analysis.badges.compute import compute_badges
from app.analysis.badges.rules import META
from app.analysis.badges.types import BadgeInput, BadgeType, Polarity

__all__ = [
    "BadgeInput",
    "BadgeType",
    "META",
    "Polarity",
    "compute_badges",
]
