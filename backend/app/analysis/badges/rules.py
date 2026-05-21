"""Merged badge registry. Per-polarity rules live in sibling modules."""

from __future__ import annotations

from app.analysis.badges.lowlight import RULES as _LOWLIGHT_RULES
from app.analysis.badges.neutral import RULES as _NEUTRAL_RULES
from app.analysis.badges.positive import RULES as _POSITIVE_RULES
from app.analysis.badges.types import BadgeMeta, BadgeRule, BadgeType

RULES: dict[BadgeType, BadgeRule] = {
    **_POSITIVE_RULES,
    **_LOWLIGHT_RULES,
    **_NEUTRAL_RULES,
}

# Display view consumed by /api/badge-types. Iterating BadgeType (not RULES)
# preserves enum-declaration order — the UI gets a stable list.
META: dict[BadgeType, BadgeMeta] = {bt: RULES[bt].meta for bt in BadgeType}

_POLARITY_RANK: dict[str, int] = {"positive": 0, "neutral": 1, "lowlight": 2}


__all__ = ["META", "RULES"]
