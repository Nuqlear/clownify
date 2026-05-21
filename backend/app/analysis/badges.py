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

BOMBERMAN_UTIL_DAMAGE_PER_MATCH = 80
THE_FLASH_BLINDS_PER_MATCH = 10
THE_TRADER_MIN_TOTAL_KILLS = 30
THE_TRADER_TRADE_RATIO = 0.20
KNIFE_MANIAC_KILLS_PER_MATCH = 0.1
HEADHUNTER_MIN_TOTAL_KILLS = 30
HEADHUNTER_HS_RATIO = 0.60
LURKER_MIN_OPENING_KILLS = 5
LURKER_MIN_TOTAL_KILLS = 30
LURKER_OPENING_RATIO = 0.10


def _q_bomberman(i: BadgeInput) -> bool:
    return (i.total_util_damage / i.matches) >= BOMBERMAN_UTIL_DAMAGE_PER_MATCH


def _q_the_flash(i: BadgeInput) -> bool:
    """Effective volume — enemies actually blinded per match.

    Switched from raw throws (≥ 12/match) because volume alone rewarded
    spam — a flash that doesn't blind anyone shouldn't count. Calibrated
    against players who consistently reach 10+ blinds per match.
    """
    return (i.total_enemies_flashed / i.matches) >= THE_FLASH_BLINDS_PER_MATCH


def _q_the_trader(i: BadgeInput) -> bool:
    if i.total_kills < THE_TRADER_MIN_TOTAL_KILLS:
        return False
    return (i.total_trade_kills / i.total_kills) >= THE_TRADER_TRADE_RATIO


def _q_knife_maniac(i: BadgeInput) -> bool:
    return (i.total_knife_kills / i.matches) >= KNIFE_MANIAC_KILLS_PER_MATCH


def _q_headhunter(i: BadgeInput) -> bool:
    if i.total_kills < HEADHUNTER_MIN_TOTAL_KILLS:
        return False
    return (i.total_headshot_kills / i.total_kills) >= HEADHUNTER_HS_RATIO


def _q_lurker(i: BadgeInput) -> bool:
    if i.total_opening_kills < LURKER_MIN_OPENING_KILLS or i.total_kills < LURKER_MIN_TOTAL_KILLS:
        return False
    return (i.total_opening_kills / i.total_kills) <= LURKER_OPENING_RATIO


# --- Lowlight (v1) ------------------------------------------------------

PACIFIST_ZERO_DAMAGE_ROUNDS_PER_MATCH = 1.0
NO_NADES_MAX_PER_MATCH = 5
THE_RENEGADE_TEAM_HARM_PER_MATCH = 8
THE_CLOWN_SELF_LOWLIGHT_PER_MATCH = 0.5
# Avg buy threshold for The Investor (≤ $700/round). Calibrated against the
# current corpus where losing-side perma-ecos drag everyone's avg well below
# traditional CS averages (~$3000-4000/round in balanced play).
THE_INVESTOR_MAX_AVG_BUY = 700
# Money Burner: full-buyer (avg ≥ $3000/round) with sub-Damage-Dealer ADR
# (≤ 60). Both signals required to avoid firing on perma-ecos.
MONEY_BURNER_MIN_AVG_BUY = 3000
MONEY_BURNER_MAX_ADR = 60


def _q_pacifist(i: BadgeInput) -> bool:
    return (i.zero_damage_rounds / i.matches) >= PACIFIST_ZERO_DAMAGE_ROUNDS_PER_MATCH


def _q_no_nades(i: BadgeInput) -> bool:
    total = (
        i.total_he_thrown
        + i.total_flashes_thrown
        + i.total_smokes_thrown
        + i.total_molotovs_thrown
    )
    return (total / i.matches) <= NO_NADES_MAX_PER_MATCH


def _q_the_renegade(i: BadgeInput) -> bool:
    team_harm = (
        i.total_teammates_flashed
        + i.team_kill_count
        + i.team_damage_high_count
        + i.team_flash_long_count
    )
    return (team_harm / i.matches) >= THE_RENEGADE_TEAM_HARM_PER_MATCH


def _q_the_clown(i: BadgeInput) -> bool:
    return (i.self_lowlight_count / i.matches) >= THE_CLOWN_SELF_LOWLIGHT_PER_MATCH


def _q_the_investor(i: BadgeInput) -> bool:
    if i.rounds_played <= 0 or i.equipment_value_spent <= 0:
        # Either no rounds tracked or economy data missing — don't fire.
        return False
    return (i.equipment_value_spent / i.rounds_played) <= THE_INVESTOR_MAX_AVG_BUY


def _q_money_burner(i: BadgeInput) -> bool:
    if i.rounds_played <= 0 or i.equipment_value_spent <= 0:
        return False
    avg_buy = i.equipment_value_spent / i.rounds_played
    adr = i.total_damage_dealt / i.rounds_played
    return avg_buy >= MONEY_BURNER_MIN_AVG_BUY and adr <= MONEY_BURNER_MAX_ADR


# --- Positive (v2 existing data) ----------------------------------------

DAMAGE_DEALER_ADR = 80
# Tightened from 12% to 18%. 12% was below the friend-group median;
# 18% picks out only the most frequent entry fraggers.
ENTRY_FRAGGER_MIN_TOTAL_KILLS = 30
ENTRY_FRAGGER_MIN_OPENING_KILLS = 10
ENTRY_FRAGGER_OPENING_RATIO = 0.18
# Per-match clutch rate. 0.3/match ≈ one clutch every 3-4 matches.
CLUTCH_MINISTER_PER_MATCH = 0.3
# Per-match smoke kill rate. 1.2/match = consistent through-smoke output,
# not just one lucky pre-fire.
PSYCHIC_PER_MATCH = 1.2
PISTOL_PETE_PER_MATCH = 2.5


def _q_damage_dealer(i: BadgeInput) -> bool:
    if i.rounds_played <= 0:
        return False
    return (i.total_damage_dealt / i.rounds_played) >= DAMAGE_DEALER_ADR


def _q_entry_fragger(i: BadgeInput) -> bool:
    if (
        i.total_kills < ENTRY_FRAGGER_MIN_TOTAL_KILLS
        or i.total_opening_kills < ENTRY_FRAGGER_MIN_OPENING_KILLS
    ):
        return False
    return (i.total_opening_kills / i.total_kills) >= ENTRY_FRAGGER_OPENING_RATIO


def _q_clutch_minister(i: BadgeInput) -> bool:
    return (i.total_clutches_won / i.matches) >= CLUTCH_MINISTER_PER_MATCH


def _q_psychic(i: BadgeInput) -> bool:
    return (i.total_smoke_kills / i.matches) >= PSYCHIC_PER_MATCH


def _q_pistol_pete(i: BadgeInput) -> bool:
    return (i.total_pistol_round_kills / i.matches) >= PISTOL_PETE_PER_MATCH


# --- Positive (v2 per-weapon) -------------------------------------------

SNIPER_MIN_TOTAL_KILLS = 30
SNIPER_MIN_AWP_KILLS = 10
SNIPER_AWP_RATIO = 0.25
SHOTGUN_GOBLIN_KILLS_PER_MATCH = 1.0


def _q_sniper(i: BadgeInput) -> bool:
    if i.total_kills < SNIPER_MIN_TOTAL_KILLS or i.awp_kills < SNIPER_MIN_AWP_KILLS:
        return False
    return (i.awp_kills / i.total_kills) >= SNIPER_AWP_RATIO


def _q_shotgun_goblin(i: BadgeInput) -> bool:
    return (i.shotgun_kills / i.matches) >= SHOTGUN_GOBLIN_KILLS_PER_MATCH


# --- Positive (v2 new data) ---------------------------------------------

THE_DEFUSER_MIN_DEFUSES = 3
THE_DEFUSER_RATIO = 0.20
# Per-match rate. drops.py uses per-round owner tracking + single-credit
# per-purchase-chain. Empirically the friend-group spread is 2.0-4.2
# drops/match; threshold 4 catches only the genuine high-volume droppers.
SUGAR_DADDY_PER_MATCH = 4


def _q_the_defuser(i: BadgeInput) -> bool:
    if i.total_defuses < THE_DEFUSER_MIN_DEFUSES or i.ct_rounds_with_defuse <= 0:
        return False
    return (i.total_defuses / i.ct_rounds_with_defuse) >= THE_DEFUSER_RATIO


def _q_sugar_daddy(i: BadgeInput) -> bool:
    return (i.total_weapons_dropped_to_teammates / i.matches) >= SUGAR_DADDY_PER_MATCH


# --- Lowlight (v2 new data) ---------------------------------------------

NO_KIT_MIN_CT_ROUNDS = 10
NO_KIT_RATIO = 0.10


def _q_no_kit(i: BadgeInput) -> bool:
    """CT side, low kit-purchase rate.

    Needs enough CT rounds AND some evidence kit data exists for this
    player. If both ``total_defuse_kits_purchased`` and ``total_defuses``
    are zero, we're likely missing the data, not observing a real
    "no kit" pattern.
    """
    if i.ct_rounds < NO_KIT_MIN_CT_ROUNDS:
        return False
    if i.total_defuse_kits_purchased == 0 and i.total_defuses == 0:
        return False
    return (i.total_defuse_kits_purchased / i.ct_rounds) < NO_KIT_RATIO


# --- Neutral (v2 new data) ----------------------------------------------

# Avg seconds alive per ROUND ≥ 70. A typical CS round runs 90-115s; 70s+
# means the player outlasts most of the action. Calibrated against the
# current corpus (median ~68s/round).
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


# ==========================================================================
# Registry — single source of truth for badge metadata + qualifier
# ==========================================================================


RULES: dict[BadgeType, BadgeRule] = {
    # --- Positive ---
    BadgeType.BOMBERMAN: BadgeRule(
        BadgeType.BOMBERMAN, "Bomberman",
        "Significant grenade and molotov damage per match.",
        "positive", _q_bomberman,
    ),
    BadgeType.THE_FLASH: BadgeRule(
        BadgeType.THE_FLASH, "The Flash",
        "Frequently blinds enemies with flashbangs.",
        "positive", _q_the_flash,
    ),
    BadgeType.THE_TRADER: BadgeRule(
        BadgeType.THE_TRADER, "The Trader",
        "A sizeable share of their kills are trade frags.",
        "positive", _q_the_trader,
    ),
    BadgeType.KNIFE_MANIAC: BadgeRule(
        BadgeType.KNIFE_MANIAC, "Knife Maniac",
        "Goes for the knife — and lands it.",
        "positive", _q_knife_maniac,
    ),
    BadgeType.HEADHUNTER: BadgeRule(
        BadgeType.HEADHUNTER, "Headhunter",
        "Most of their kills are headshots.",
        "positive", _q_headhunter,
    ),
    BadgeType.LURKER: BadgeRule(
        BadgeType.LURKER, "Lurker",
        "Rarely takes the opening duel, but still racks up frags.",
        "positive", _q_lurker,
    ),
    BadgeType.DAMAGE_DEALER: BadgeRule(
        BadgeType.DAMAGE_DEALER, "Damage Dealer",
        "Consistent damage output per round.",
        "positive", _q_damage_dealer,
    ),
    BadgeType.ENTRY_FRAGGER: BadgeRule(
        BadgeType.ENTRY_FRAGGER, "Entry Fragger",
        "Takes the first peek on a sizeable share of their kills.",
        "positive", _q_entry_fragger,
    ),
    BadgeType.CLUTCH_MINISTER: BadgeRule(
        BadgeType.CLUTCH_MINISTER, "Clutch Minister",
        "Wins clutches at a high rate.",
        "positive", _q_clutch_minister,
    ),
    BadgeType.PSYCHIC: BadgeRule(
        BadgeType.PSYCHIC, "Psychic",
        "Reads through smokes — frequent through-smoke kills.",
        "positive", _q_psychic,
    ),
    BadgeType.PISTOL_PETE: BadgeRule(
        BadgeType.PISTOL_PETE, "Pistol Pete",
        "Crushes pistol rounds.",
        "positive", _q_pistol_pete,
    ),
    BadgeType.SNIPER: BadgeRule(
        BadgeType.SNIPER, "Sniper",
        "A sizeable share of their kills come from the AWP.",
        "positive", _q_sniper,
    ),
    BadgeType.SHOTGUN_GOBLIN: BadgeRule(
        BadgeType.SHOTGUN_GOBLIN, "Shotgun Goblin",
        "Lands shotgun frags more often than most.",
        "positive", _q_shotgun_goblin,
    ),
    BadgeType.THE_DEFUSER: BadgeRule(
        BadgeType.THE_DEFUSER, "The Defuser",
        "Often the one defusing when CTs save the round.",
        "positive", _q_the_defuser,
    ),
    BadgeType.SUGAR_DADDY: BadgeRule(
        BadgeType.SUGAR_DADDY, "Sugar Daddy",
        "Drops weapons for teammates more than most.",
        "positive", _q_sugar_daddy,
    ),
    # --- Lowlight ---
    BadgeType.PACIFIST: BadgeRule(
        BadgeType.PACIFIST, "Pacifist",
        "Frequently finishes a round without dealing damage.",
        "lowlight", _q_pacifist,
    ),
    BadgeType.NO_NADES: BadgeRule(
        BadgeType.NO_NADES, "No Nades",
        "Skimps on utility — barely throws grenades.",
        "lowlight", _q_no_nades,
    ),
    BadgeType.THE_RENEGADE: BadgeRule(
        BadgeType.THE_RENEGADE, "The Renegade",
        "Hurts teammates often — flashes, damage, or kills.",
        "lowlight", _q_the_renegade,
    ),
    BadgeType.THE_CLOWN: BadgeRule(
        BadgeType.THE_CLOWN, "The Clown",
        "Self-frags, fall deaths, and dying with a nade in hand.",
        "lowlight", _q_the_clown,
    ),
    BadgeType.THE_INVESTOR: BadgeRule(
        BadgeType.THE_INVESTOR, "The Investor",
        "Perma-saves more than they buy.",
        "lowlight", _q_the_investor,
    ),
    BadgeType.MONEY_BURNER: BadgeRule(
        BadgeType.MONEY_BURNER, "Money Burner",
        "Spends big every round and has little to show for it.",
        "lowlight", _q_money_burner,
    ),
    BadgeType.NO_KIT: BadgeRule(
        BadgeType.NO_KIT, "No Kit",
        "Rarely buys a defuse kit on CT.",
        "lowlight", _q_no_kit,
    ),
    # --- Neutral ---
    BadgeType.ANCIENT_ONE: BadgeRule(
        BadgeType.ANCIENT_ONE, "Ancient One",
        "Outlasts the action — alive for most of the round.",
        "neutral", _q_ancient_one,
    ),
    BadgeType.C4_COURIER: BadgeRule(
        BadgeType.C4_COURIER, "C4 courier",
        "Often the one planting the bomb.",
        "neutral", _q_c4_courier,
    ),
}


# Back-compat: existing callers (``api/badges.py``, tests) read META. It's
# now a view derived from RULES. Order matches enum declaration order, same
# as before.
META: dict[BadgeType, BadgeMeta] = {bt: RULES[bt].meta for bt in BadgeType}


# ------------------------------------------------------------------ compute


_POLARITY_RANK: dict[str, int] = {"positive": 0, "neutral": 1, "lowlight": 2}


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


# Import-time guard: every BadgeType must have a rule. Catches "added an
# enum member but forgot the rule" mistakes before they hit production.
def _check_completeness() -> None:
    missing = set(BadgeType) - set(RULES)
    if missing:
        raise RuntimeError(f"badges.py: RULES is missing entries for {sorted(missing)}")


_check_completeness()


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
