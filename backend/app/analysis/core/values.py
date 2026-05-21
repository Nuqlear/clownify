"""Domain values produced by parsing and consumed across stages.

All ``StrEnum`` so their ``.value`` is byte-identical to today's strings
in the database. No migrations needed when these are adopted.
"""

from __future__ import annotations

from enum import StrEnum


class MatchType(StrEnum):
    PREMIER = "premier"
    COMPETITIVE = "competitive"
    WINGMAN = "wingman"
    UNKNOWN = "unknown"


# CCSPlayerController.m_iCompetitiveRankType integer → MatchType.
RANK_TYPE_TO_MATCH_TYPE: dict[int, MatchType] = {
    11: MatchType.PREMIER,
    12: MatchType.COMPETITIVE,
    7: MatchType.WINGMAN,
}


class RoundWinType(StrEnum):
    BOMB = "bomb"
    DEFUSE = "defuse"
    TIME = "time"
    ELIM = "elim"


class BombEvent(StrEnum):
    PLANT = "plant"
    DEFUSE = "defuse"
    DROP = "drop"
    PICKUP = "pickup"
    DETONATE = "detonate"


class GrenadeType(StrEnum):
    SMOKE = "smoke"
    FLASHBANG = "flashbang"
    HEGRENADE = "hegrenade"
    MOLOTOV = "molotov"
    INCENDIARY = "incendiary"
    DECOY = "decoy"


__all__ = [
    "RANK_TYPE_TO_MATCH_TYPE",
    "BombEvent",
    "GrenadeType",
    "MatchType",
    "RoundWinType",
]
