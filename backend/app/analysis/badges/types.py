"""Player badge registry + computation.

Badges are persistent playstyle traits derived from aggregate stats
across a player's match window. Each badge has a single qualification
rule (no tiers in v1).

Each badge is a ``BadgeRule`` object combining its display metadata with
a ``qualifies(BadgeInput) -> bool`` callable. ``compute_badges`` simply
iterates the ``RULES`` registry and asks each rule. There is no central
switch.

To add a badge:

  1. Add a ``BadgeType`` member.
  2. Add a ``BadgeRule`` entry to ``RULES`` (label / description /
     polarity / qualifier function).

The qualifier should be a small named ``_q_*`` function so its docstring
can carry the calibration notes (why this threshold, against what
corpus).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Callable, Literal

Polarity = Literal["positive", "lowlight", "neutral"]


class BadgeType(StrEnum):
    # Positive — v1
    BOMBERMAN = "bomberman"
    THE_FLASH = "the_flash"
    THE_TRADER = "the_trader"
    KNIFE_MANIAC = "knife_maniac"
    HEADHUNTER = "headhunter"
    LURKER = "lurker"
    # Positive — v2 (existing data)
    DAMAGE_DEALER = "damage_dealer"
    ENTRY_FRAGGER = "entry_fragger"
    CLUTCH_MINISTER = "clutch_minister"
    PSYCHIC = "psychic"
    PISTOL_PETE = "pistol_pete"
    # Positive — v2 (per-weapon kill aggregation)
    SNIPER = "sniper"
    SHOTGUN_GOBLIN = "shotgun_goblin"
    # Positive — v2 (new data)
    THE_DEFUSER = "the_defuser"
    SUGAR_DADDY = "sugar_daddy"
    # Lowlight — v1
    PACIFIST = "pacifist"
    NO_NADES = "no_nades"
    THE_RENEGADE = "the_renegade"
    THE_CLOWN = "the_clown"
    THE_INVESTOR = "the_investor"
    MONEY_BURNER = "money_burner"
    # Lowlight — v2 (new data)
    NO_KIT = "no_kit"
    # Neutral — v2 (new data)
    ANCIENT_ONE = "ancient_one"
    C4_COURIER = "c4_courier"


@dataclass(frozen=True)
class BadgeInput:
    """Every per-player aggregate any badge might need.

    Built in ``services/player_stats.py`` from match_player_stats +
    highlight_candidates queries. Counts are summed across the player's
    last N matches (see ``Settings.badge_match_window``); averages are
    derived by dividing by ``matches``.
    """

    matches: int
    rounds_played: int  # sum of rounds across matches (proxy: 24/match if not tracked)
    total_kills: int
    total_deaths: int
    total_headshot_kills: int
    total_util_damage: int
    total_flashes_thrown: int
    total_enemies_flashed: int
    total_teammates_flashed: int
    total_he_thrown: int
    total_smokes_thrown: int
    total_molotovs_thrown: int
    total_knife_kills: int
    total_opening_kills: int
    total_trade_kills: int
    equipment_value_spent: int

    # Highlight counts (from highlight_candidates aggregation)
    zero_damage_rounds: int
    team_kill_count: int
    team_damage_high_count: int
    team_flash_long_count: int
    self_lowlight_count: int  # self_kill_grenade + self_kill_fall + self_flash_then_died + nade_in_hand_at_death

    # v2 additions ----------------------------------------------------------
    # Existing-data quick wins
    total_damage_dealt: int = 0
    total_smoke_kills: int = 0
    total_pistol_round_kills: int = 0   # sum(kd_pistol_k)
    total_clutches_won: int = 0          # sum(clutch_1v1_won..clutch_1v5_won)
    # Per-weapon kills (Sniper / Shotgun Goblin) — derived from kills table
    awp_kills: int = 0
    shotgun_kills: int = 0
    # New-data signals
    total_seconds_alive: int = 0
    total_weapons_dropped_to_teammates: int = 0
    total_defuse_kits_purchased: int = 0
    # Bomb-event attribution
    total_plants: int = 0       # rounds where this player planted
    total_defuses: int = 0      # rounds where this player defused
    t_rounds: int = 0           # rounds played as T (denominator for C4 courier)
    ct_rounds: int = 0          # rounds played as CT (denominator for The Defuser / No Kit)
    # Rounds where a plant happened (denominator for C4 courier — only those
    # rounds were "plant-eligible," i.e. someone actually managed to plant)
    rounds_with_plant: int = 0
    # CT rounds that ended in defuse (denominator for The Defuser)
    ct_rounds_with_defuse: int = 0


@dataclass(frozen=True)
class BadgeMeta:
    """Display-only view over ``BadgeRule``. Surfaced via /api/badge-types."""

    key: BadgeType
    label: str
    description: str
    polarity: Polarity


@dataclass(frozen=True)
class BadgeRule:
    """One badge — its display metadata + its qualifying rule."""

    key: BadgeType
    label: str
    description: str
    polarity: Polarity
    qualifies: Callable[[BadgeInput], bool]

    @property
    def meta(self) -> BadgeMeta:
        return BadgeMeta(self.key, self.label, self.description, self.polarity)


# ==========================================================================
# Qualifier rules
#
# Each rule is one small function. Thresholds are module-level constants so
# they're discoverable + tunable; the calibration story lives in the
# function's docstring.
# ==========================================================================


# --- Positive (v1) ------------------------------------------------------
