"""``compute_badges`` orchestrator + import-time completeness guard."""

from __future__ import annotations

from app.analysis.badges.rules import RULES, _POLARITY_RANK
from app.analysis.badges.types import BadgeInput, BadgeType


def compute_badges(inp: BadgeInput, *, min_matches: int) -> list[BadgeType]:
    """Return the badge keys this player qualifies for.

    Output order: positive → neutral → lowlight, with badges of the same
    polarity in their enum-declaration order. Stable, so the UI doesn't
    need to sort.
    """
    if inp.matches < min_matches:
        return []
    out = [bt for bt in BadgeType if RULES[bt].qualifies(inp)]
    out.sort(key=lambda b: _POLARITY_RANK.get(RULES[b].polarity, 99))
    return out


# Catches "added a BadgeType member but forgot the rule" at import time.
_missing = set(BadgeType) - set(RULES)
if _missing:
    raise RuntimeError(f"badges: RULES is missing entries for {sorted(_missing)}")
del _missing
