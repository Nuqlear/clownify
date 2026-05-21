"""Single source of truth for highlight type metadata.

Every detector emits a ``HighlightType`` enum member. The ``META`` registry
maps each type to its display label, one-sentence description, polarity, and
base score. The ``/api/highlight-types`` endpoint exposes this registry so
the frontend can drive labels + tooltips without hard-coding anything.

To add a new highlight type:
  1. Add a member to ``HighlightType`` below.
  2. Add a ``HighlightTypeMeta`` entry to ``META``.
  3. Wire its detector into ``app.analysis.highlights.detect_highlights``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

Polarity = Literal["positive", "lowlight", "neutral"]


class HighlightType(StrEnum):
    # Skill — always-emit
    ACE = "ace"
    CLUTCH_1V5_WON = "clutch_1v5_won"
    MULTI_KILL_3_IN_5S = "multi_kill_3_in_5s"
    MULTI_KILL_4_IN_5S = "multi_kill_4_in_5s"
    MULTI_KILL_5_IN_5S = "multi_kill_5_in_5s"
    # Skill — gated by clutch_is_meaningful
    CLUTCH_1V4_WON = "clutch_1v4_won"
    CLUTCH_1V3_WON = "clutch_1v3_won"
    CLUTCH_1V2_WON = "clutch_1v2_won"
    # Round performance (event-level, no MVP attribution)
    CLEAN_ROUND = "clean_round"
    # Specialty kills / mechanical
    KNIFE_KILL = "knife_kill"
    GRENADE_KILL = "grenade_kill"
    SMOKE_KILL = "smoke_kill"
    NOSCOPE_KILL = "noscope_kill"
    WALLBANG_MULTI = "wallbang_multi"
    AWP_MULTI_FRAG = "awp_multi_frag"
    AWP_COLLAT = "awp_collat"
    CLUTCH_DEFUSE = "clutch_defuse"
    UTIL_HEAVY_ROUND = "util_heavy_round"
    PISTOL_ROUND_MVP = "pistol_round_mvp"
    MULTI_BLIND = "multi_blind"
    FLASH_ASSIST_ROUND = "flash_assist_round"
    # Lowlights
    TEAM_KILL = "team_kill"
    SELF_KILL_GRENADE = "self_kill_grenade"
    SELF_KILL_FALL = "self_kill_fall"
    SELF_FLASH_THEN_DIED = "self_flash_then_died"
    TEAM_FLASH_LONG = "team_flash_long"
    TEAM_DAMAGE_HIGH = "team_damage_high"
    GOT_KNIFED = "got_knifed"
    GOT_BURNED_TO_DEATH = "got_burned_to_death"
    NADE_IN_HAND_AT_DEATH = "nade_in_hand_at_death"
    ZERO_DAMAGE_ROUND = "zero_damage_round"
    WHIFFED_AWP = "whiffed_awp"
    ECO_VICTIM = "eco_victim"
    # Neutrals
    KNIFE_FIGHT = "knife_fight"
    LAST_SECOND_DEFUSE = "last_second_defuse"


@dataclass(frozen=True)
class HighlightTypeMeta:
    """Per-type metadata served via /api/highlight-types and used internally."""

    key: HighlightType
    label: str
    description: str
    polarity: Polarity
    base_score: int


# Ordered roughly by category — purely cosmetic, the API serves them in
# whatever order they appear here. Keep label short (≤ 2 words ideal),
# description as one sentence — both are user-visible.
META: dict[HighlightType, HighlightTypeMeta] = {
    # --- skill: always-emit ---
    HighlightType.ACE: HighlightTypeMeta(
        HighlightType.ACE, "Ace",
        "5 kills in one round.",
        "positive", 100,
    ),
    HighlightType.CLUTCH_1V5_WON: HighlightTypeMeta(
        HighlightType.CLUTCH_1V5_WON, "1v5 clutch",
        "Last alive, won the round against 5 opponents.",
        "positive", 95,
    ),
    HighlightType.MULTI_KILL_3_IN_5S: HighlightTypeMeta(
        HighlightType.MULTI_KILL_3_IN_5S, "3K burst",
        "3 kills inside a 5-second window.",
        "positive", 30,
    ),
    HighlightType.MULTI_KILL_4_IN_5S: HighlightTypeMeta(
        HighlightType.MULTI_KILL_4_IN_5S, "4K burst",
        "4 kills inside a 5-second window.",
        "positive", 70,
    ),
    HighlightType.MULTI_KILL_5_IN_5S: HighlightTypeMeta(
        HighlightType.MULTI_KILL_5_IN_5S, "5K burst",
        "5 kills inside a 5-second window.",
        "positive", 120,
    ),
    # --- skill: gated ---
    HighlightType.CLUTCH_1V4_WON: HighlightTypeMeta(
        HighlightType.CLUTCH_1V4_WON, "1v4 clutch",
        "Last alive, won 1v4 in a meaningful round (overtime, eco vs full buy, or late + close).",
        "positive", 80,
    ),
    HighlightType.CLUTCH_1V3_WON: HighlightTypeMeta(
        HighlightType.CLUTCH_1V3_WON, "1v3 clutch",
        "Last alive, won 1v3 in a meaningful round (overtime, eco vs full buy, or late + close).",
        "positive", 55,
    ),
    HighlightType.CLUTCH_1V2_WON: HighlightTypeMeta(
        HighlightType.CLUTCH_1V2_WON, "1v2 clutch",
        "Last alive, won 1v2 in a meaningful round (overtime, eco vs full buy, or late + close).",
        "positive", 25,
    ),
    # --- round performance ---
    HighlightType.CLEAN_ROUND: HighlightTypeMeta(
        HighlightType.CLEAN_ROUND, "Clean round",
        "Got 3+ kills, took zero damage, and survived the round.",
        "positive", 15,
    ),
    # --- specialty kills / mechanical ---
    HighlightType.KNIFE_KILL: HighlightTypeMeta(
        HighlightType.KNIFE_KILL, "Knife kill",
        "Killed an opponent with a knife.",
        "positive", 25,
    ),
    HighlightType.GRENADE_KILL: HighlightTypeMeta(
        HighlightType.GRENADE_KILL, "Grenade kill",
        "Killed an opponent with a grenade (HE / molotov / inferno).",
        "positive", 18,
    ),
    HighlightType.SMOKE_KILL: HighlightTypeMeta(
        HighlightType.SMOKE_KILL, "Smoke kill",
        "Shot through a live smoke grenade for the kill.",
        "positive", 18,
    ),
    HighlightType.NOSCOPE_KILL: HighlightTypeMeta(
        HighlightType.NOSCOPE_KILL, "Noscope",
        "AWP / SSG kill without scoping in.",
        "positive", 30,
    ),
    HighlightType.WALLBANG_MULTI: HighlightTypeMeta(
        HighlightType.WALLBANG_MULTI, "Wallbang multi",
        "2+ kills through walls in one round.",
        "positive", 25,
    ),
    HighlightType.AWP_MULTI_FRAG: HighlightTypeMeta(
        HighlightType.AWP_MULTI_FRAG, "AWP multi",
        "3+ AWP kills in one round.",
        "positive", 30,
    ),
    HighlightType.AWP_COLLAT: HighlightTypeMeta(
        HighlightType.AWP_COLLAT, "AWP collat",
        "Two AWP kills with one bullet — penetration double.",
        "positive", 60,
    ),
    HighlightType.CLUTCH_DEFUSE: HighlightTypeMeta(
        HighlightType.CLUTCH_DEFUSE, "Clutch defuse",
        "Defused the bomb while four CT teammates were already dead.",
        "positive", 60,
    ),
    HighlightType.UTIL_HEAVY_ROUND: HighlightTypeMeta(
        HighlightType.UTIL_HEAVY_ROUND, "Util-heavy",
        "Dealt 50+ HP of grenade damage (HE + molotov) in one round.",
        "positive", 25,
    ),
    HighlightType.PISTOL_ROUND_MVP: HighlightTypeMeta(
        HighlightType.PISTOL_ROUND_MVP, "Pistol MVP",
        "Round MVP on a pistol round (round 1 / 13 / 25 / 31).",
        "positive", 30,
    ),
    HighlightType.MULTI_BLIND: HighlightTypeMeta(
        HighlightType.MULTI_BLIND, "Multi-blind",
        "One flash grenade blinded 2+ enemies for at least 1 second each.",
        "positive", 25,
    ),
    HighlightType.FLASH_ASSIST_ROUND: HighlightTypeMeta(
        HighlightType.FLASH_ASSIST_ROUND, "Flash assists",
        "Set up 2+ flash-assisted kills in one round.",
        "positive", 20,
    ),
    # --- lowlights ---
    HighlightType.TEAM_KILL: HighlightTypeMeta(
        HighlightType.TEAM_KILL, "Team kill",
        "Killed a teammate (friendly fire).",
        "lowlight", 40,
    ),
    HighlightType.SELF_KILL_GRENADE: HighlightTypeMeta(
        HighlightType.SELF_KILL_GRENADE, "Self-frag (nade)",
        "Killed yourself with your own grenade (HE bounce-back, lobbed at feet, or stood in your own molly).",
        "lowlight", 40,
    ),
    HighlightType.SELF_KILL_FALL: HighlightTypeMeta(
        HighlightType.SELF_KILL_FALL, "Self-frag (fall)",
        "Fell to your death with no enemy involvement.",
        "lowlight", 30,
    ),
    HighlightType.SELF_FLASH_THEN_DIED: HighlightTypeMeta(
        HighlightType.SELF_FLASH_THEN_DIED, "Self-flashed, died",
        "Blinded yourself for 2+ seconds and got killed by an enemy while blind.",
        "lowlight", 45,
    ),
    HighlightType.TEAM_FLASH_LONG: HighlightTypeMeta(
        HighlightType.TEAM_FLASH_LONG, "Long team flash",
        "Flashed a teammate for 3 or more seconds.",
        "lowlight", 15,
    ),
    HighlightType.TEAM_DAMAGE_HIGH: HighlightTypeMeta(
        HighlightType.TEAM_DAMAGE_HIGH, "High team damage",
        "Dealt 80+ HP of damage to teammates in one round (without killing them).",
        "lowlight", 25,
    ),
    HighlightType.GOT_KNIFED: HighlightTypeMeta(
        HighlightType.GOT_KNIFED, "Got knifed",
        "An enemy killed you with a knife.",
        "lowlight", 30,
    ),
    HighlightType.GOT_BURNED_TO_DEATH: HighlightTypeMeta(
        HighlightType.GOT_BURNED_TO_DEATH, "Burned to death",
        "Killed by an enemy fire grenade (molotov / inferno).",
        "lowlight", 30,
    ),
    HighlightType.NADE_IN_HAND_AT_DEATH: HighlightTypeMeta(
        HighlightType.NADE_IN_HAND_AT_DEATH, "Died holding nade",
        "Killed by an enemy while you were holding an unthrown grenade.",
        "lowlight", 30,
    ),
    HighlightType.ZERO_DAMAGE_ROUND: HighlightTypeMeta(
        HighlightType.ZERO_DAMAGE_ROUND, "0 damage round",
        "Alive for 45+ seconds of the round and dealt zero damage.",
        "lowlight", 20,
    ),
    HighlightType.WHIFFED_AWP: HighlightTypeMeta(
        HighlightType.WHIFFED_AWP, "Whiffed AWP",
        "Fired 3+ AWP shots in a round, landed zero hits, and died with the AWP.",
        "lowlight", 25,
    ),
    HighlightType.ECO_VICTIM: HighlightTypeMeta(
        HighlightType.ECO_VICTIM, "Eco'd",
        "Killed by a pistol while you were on full buy and the killer was on eco.",
        "lowlight", 18,
    ),
    # --- neutrals ---
    HighlightType.KNIFE_FIGHT: HighlightTypeMeta(
        HighlightType.KNIFE_FIGHT, "Knife fight",
        "Two players exchanged knife hits within 4 seconds; you survived.",
        "neutral", 40,
    ),
    HighlightType.LAST_SECOND_DEFUSE: HighlightTypeMeta(
        HighlightType.LAST_SECOND_DEFUSE, "Last-second defuse",
        "Defused the bomb with under 2 seconds remaining.",
        "neutral", 35,
    ),
}


# --- Derived views (used by detectors + persistence) ----------------------
# These are derived from META so the registry is the single source of truth.
# Keys are the .value strings so existing code that indexes by string keeps
# working without churn.

BASE_SCORES: dict[str, int] = {t.value: m.base_score for t, m in META.items()}
POLARITY: dict[str, Polarity] = {t.value: m.polarity for t, m in META.items()}
LOWLIGHT_TYPES: frozenset[str] = frozenset(
    t.value for t, m in META.items() if m.polarity == "lowlight"
)
NEUTRAL_TYPES: frozenset[str] = frozenset(
    t.value for t, m in META.items() if m.polarity == "neutral"
)


# Assert consistency at import time — catches "added enum member but forgot
# META entry" mistakes before they hit production.
def _check_completeness() -> None:
    missing = set(HighlightType) - set(META)
    if missing:
        raise RuntimeError(
            f"highlight_types.py: META is missing entries for {sorted(missing)}"
        )


_check_completeness()


__all__ = [
    "BASE_SCORES",
    "HighlightType",
    "HighlightTypeMeta",
    "LOWLIGHT_TYPES",
    "META",
    "NEUTRAL_TYPES",
    "POLARITY",
    "Polarity",
]
