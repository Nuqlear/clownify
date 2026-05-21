"""``badges`` package — player badge types, rules, and computation.

Re-exports the public API so external callers keep working:
``from app.analysis.badges import BadgeType, BadgeInput, compute_badges, META``.
"""

from __future__ import annotations

from app.analysis.badges.compute import compute_badges
from app.analysis.badges.rules import META, RULES
from app.analysis.badges.types import (
    BadgeInput,
    BadgeMeta,
    BadgeRule,
    BadgeType,
    Polarity,
)

__all__ = [
    "BadgeInput",
    "BadgeMeta",
    "BadgeRule",
    "BadgeType",
    "META",
    "Polarity",
    "RULES",
    "compute_badges",
]
