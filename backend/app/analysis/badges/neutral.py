"""Neutral-polarity badges — qualifiers + thresholds + rules."""

from __future__ import annotations

from app.analysis.badges.types import BadgeInput, BadgeRule, BadgeType

# A typical CS round runs 90-115s; 70s+ means the player outlasts most of
# the action. Calibrated against the current corpus (median ~68s/round).
ANCIENT_ONE_SECONDS_PER_ROUND = 70
C4_COURIER_MIN_PLANTS = 5
C4_COURIER_RATIO = 0.20


def _q_ancient_one(i: BadgeInput) -> bool:
    if i.rounds_played <= 0:
        return False
    return (i.total_seconds_alive / i.rounds_played) >= ANCIENT_ONE_SECONDS_PER_ROUND


def _q_c4_courier(i: BadgeInput) -> bool:
    if i.total_plants < C4_COURIER_MIN_PLANTS or i.rounds_with_plant <= 0:
        return False
    return (i.total_plants / i.rounds_with_plant) >= C4_COURIER_RATIO


RULES: dict[BadgeType, BadgeRule] = {
    BadgeType.ANCIENT_ONE: BadgeRule(
        BadgeType.ANCIENT_ONE,
        "Ancient One",
        "Outlasts the action — alive for most of the round.",
        "neutral",
        _q_ancient_one,
    ),
    BadgeType.C4_COURIER: BadgeRule(
        BadgeType.C4_COURIER,
        "C4 courier",
        "Often the one planting the bomb.",
        "neutral",
        _q_c4_courier,
    ),
}


__all__ = ["RULES"]
