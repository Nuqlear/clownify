"""Substring classifiers for awpy string values.

awpy emits free-form strings for grenade class names (``"CFlashbangProjectile"``)
and round-end reasons (``"bomb_exploded"``, ``"target_bombed"``, …). These
classifiers normalise to the ``GrenadeType`` and ``RoundWinType`` enums.
"""

from __future__ import annotations

from typing import Any

from app.analysis.core.values import GrenadeType, RoundWinType

_GRENADE_SUBSTRINGS: tuple[tuple[str, GrenadeType], ...] = (
    ("flash", GrenadeType.FLASHBANG),
    ("smoke", GrenadeType.SMOKE),
    ("incendiary", GrenadeType.INCENDIARY),
    ("molotov", GrenadeType.MOLOTOV),
    ("decoy", GrenadeType.DECOY),
)


def classify_grenade(raw: Any) -> GrenadeType | None:
    """Map an awpy grenade class name or slug to ``GrenadeType``, or ``None``."""
    if not isinstance(raw, str):
        return None
    r = raw.lower()
    for sub, gt in _GRENADE_SUBSTRINGS:
        if sub in r:
            return gt
    if "he" in r and "grenade" in r:
        return GrenadeType.HEGRENADE
    return None


def classify_win_type(reason: Any) -> RoundWinType | None:
    """Map an awpy round-end reason string to ``RoundWinType``, or ``None``."""
    if reason is None:
        return None
    s = str(reason).lower()
    # "defus" must precede "bomb": ``bomb_defused`` contains both.
    if "defus" in s:
        return RoundWinType.DEFUSE
    if "bomb" in s:
        return RoundWinType.BOMB
    if "time" in s:
        return RoundWinType.TIME
    if "elim" in s or "kill" in s:
        return RoundWinType.ELIM
    return None


__all__ = ["classify_grenade", "classify_win_type"]
