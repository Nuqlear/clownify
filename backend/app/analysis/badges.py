"""Player badge registry + computation.

Badges are persistent playstyle traits derived from aggregate stats across
a player's matches (the player profile's selected time window). Each badge
has a single qualifying threshold; no tiers in v1.

Pattern mirrors ``highlight_types.py``: ``BadgeType`` StrEnum + ``META``
registry + import-time completeness check. ``compute_badges(BadgeInput)``
returns the keys a player qualifies for.

To add a badge:
  1. Add a ``BadgeType`` member.
  2. Add a ``BadgeMeta`` entry to ``META``.
  3. Add a branch to ``_qualifies``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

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
class BadgeMeta:
    key: BadgeType
    label: str
    description: str
    polarity: Polarity
    # Default eligibility floor. Some badges override (e.g. shotgun_goblin
    # needs 5 to filter out small-sample players like newcomers).
    min_matches: int = 2


META: dict[BadgeType, BadgeMeta] = {
    # --- Positive ---
    BadgeType.BOMBERMAN: BadgeMeta(
        BadgeType.BOMBERMAN, "Bomberman",
        "Significant grenade and molotov damage per match.",
        "positive",
    ),
    BadgeType.THE_FLASH: BadgeMeta(
        BadgeType.THE_FLASH, "The Flash",
        "Frequently blinds enemies with flashbangs.",
        "positive",
    ),
    BadgeType.THE_TRADER: BadgeMeta(
        BadgeType.THE_TRADER, "The Trader",
        "A sizeable share of their kills are trade frags.",
        "positive",
    ),
    BadgeType.KNIFE_MANIAC: BadgeMeta(
        BadgeType.KNIFE_MANIAC, "Knife Maniac",
        "Goes for the knife — and lands it.",
        "positive",
    ),
    BadgeType.HEADHUNTER: BadgeMeta(
        BadgeType.HEADHUNTER, "Headhunter",
        "Most of their kills are headshots.",
        "positive",
    ),
    BadgeType.LURKER: BadgeMeta(
        BadgeType.LURKER, "Lurker",
        "Rarely takes the opening duel, but still racks up frags.",
        "positive",
    ),
    # --- Lowlight ---
    BadgeType.PACIFIST: BadgeMeta(
        BadgeType.PACIFIST, "Pacifist",
        "Frequently finishes a round without dealing damage.",
        "lowlight",
    ),
    BadgeType.NO_NADES: BadgeMeta(
        BadgeType.NO_NADES, "No Nades",
        "Skimps on utility — barely throws grenades.",
        "lowlight",
    ),
    BadgeType.THE_RENEGADE: BadgeMeta(
        BadgeType.THE_RENEGADE, "The Renegade",
        "Hurts teammates often — flashes, damage, or kills.",
        "lowlight",
    ),
    BadgeType.THE_CLOWN: BadgeMeta(
        BadgeType.THE_CLOWN, "The Clown",
        "Self-frags, fall deaths, and dying with a nade in hand.",
        "lowlight",
    ),
    BadgeType.THE_INVESTOR: BadgeMeta(
        BadgeType.THE_INVESTOR, "The Investor",
        "Perma-saves more than they buy.",
        "lowlight",
    ),
    BadgeType.MONEY_BURNER: BadgeMeta(
        BadgeType.MONEY_BURNER, "Money Burner",
        "Spends big every round and has little to show for it.",
        "lowlight",
    ),
    # --- v2 Positive: existing-data quick wins ---
    BadgeType.DAMAGE_DEALER: BadgeMeta(
        BadgeType.DAMAGE_DEALER, "Damage Dealer",
        "Consistent damage output per round.",
        "positive",
    ),
    BadgeType.ENTRY_FRAGGER: BadgeMeta(
        BadgeType.ENTRY_FRAGGER, "Entry Fragger",
        "Takes the first peek on a sizeable share of their kills.",
        "positive",
    ),
    BadgeType.CLUTCH_MINISTER: BadgeMeta(
        BadgeType.CLUTCH_MINISTER, "Clutch Minister",
        "Wins clutches at a high rate.",
        "positive",
    ),
    BadgeType.PSYCHIC: BadgeMeta(
        BadgeType.PSYCHIC, "Psychic",
        "Reads through smokes — frequent through-smoke kills.",
        "positive",
    ),
    BadgeType.PISTOL_PETE: BadgeMeta(
        BadgeType.PISTOL_PETE, "Pistol Pete",
        "Crushes pistol rounds.",
        "positive",
    ),
    # --- v2 Positive: per-weapon ---
    BadgeType.SNIPER: BadgeMeta(
        BadgeType.SNIPER, "Sniper",
        "A sizeable share of their kills come from the AWP.",
        "positive",
    ),
    BadgeType.SHOTGUN_GOBLIN: BadgeMeta(
        BadgeType.SHOTGUN_GOBLIN, "Shotgun Goblin",
        "Lands shotgun frags more often than most.",
        "positive", min_matches=5,
    ),
    # --- v2 Positive: new-data ---
    BadgeType.THE_DEFUSER: BadgeMeta(
        BadgeType.THE_DEFUSER, "The Defuser",
        "Often the one defusing when CTs save the round.",
        "positive",
    ),
    BadgeType.SUGAR_DADDY: BadgeMeta(
        BadgeType.SUGAR_DADDY, "Sugar Daddy",
        "Drops weapons for teammates more than most.",
        "positive",
    ),
    # --- v2 Lowlight: new-data ---
    BadgeType.NO_KIT: BadgeMeta(
        BadgeType.NO_KIT, "No Kit",
        "Rarely buys a defuse kit on CT.",
        "lowlight",
    ),
    # --- v2 Neutral: new-data ---
    BadgeType.ANCIENT_ONE: BadgeMeta(
        BadgeType.ANCIENT_ONE, "Ancient One",
        "Outlasts the action — alive for most of the round.",
        "neutral",
    ),
    BadgeType.C4_COURIER: BadgeMeta(
        BadgeType.C4_COURIER, "C4 courier",
        "Often the one planting the bomb.",
        "neutral",
    ),
}


@dataclass(frozen=True)
class BadgeInput:
    """Every per-player aggregate any badge might need.

    Built in ``services/player_stats.py`` from the existing match_player_stats
    + highlight_candidates queries. Counts are summed across all matches in
    the selected time window; averages are derived by dividing by ``matches``.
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


# ------------------------------------------------------------------ logic


_POLARITY_RANK: dict[str, int] = {"positive": 0, "neutral": 1, "lowlight": 2}


def compute_badges(inp: BadgeInput) -> list[BadgeType]:
    """Return the badge keys this player qualifies for, ordered by polarity.

    Output ordering: positive → neutral → lowlight, with badges of the same
    polarity in their enum-declaration order. Stable so the UI doesn't need
    to sort.
    """
    out: list[BadgeType] = []
    for badge in BadgeType:
        meta = META[badge]
        if inp.matches < meta.min_matches:
            continue
        if _qualifies(badge, inp):
            out.append(badge)
    out.sort(key=lambda b: _POLARITY_RANK.get(META[b].polarity, 99))
    return out


def _qualifies(badge: BadgeType, inp: BadgeInput) -> bool:
    """Per-badge qualification rule. See plan/design doc for thresholds."""
    m = inp.matches

    if badge is BadgeType.BOMBERMAN:
        return (inp.total_util_damage / m) >= 80

    if badge is BadgeType.THE_FLASH:
        # Effective volume: enemies actually blinded per match. Switched
        # from raw throws (≥12/match) because volume alone rewarded spam
        # — a flash that doesn't blind anyone shouldn't count. Calibrated
        # against players who consistently reach 10+ blinds per match.
        return (inp.total_enemies_flashed / m) >= 10

    if badge is BadgeType.THE_TRADER:
        if inp.total_kills < 30:
            return False
        return (inp.total_trade_kills / inp.total_kills) >= 0.20

    if badge is BadgeType.KNIFE_MANIAC:
        return (inp.total_knife_kills / m) >= 0.1

    if badge is BadgeType.HEADHUNTER:
        if inp.total_kills < 30:
            return False
        return (inp.total_headshot_kills / inp.total_kills) >= 0.60

    if badge is BadgeType.LURKER:
        if inp.total_opening_kills < 5 or inp.total_kills < 30:
            return False
        return (inp.total_opening_kills / inp.total_kills) <= 0.10

    if badge is BadgeType.PACIFIST:
        return (inp.zero_damage_rounds / m) >= 1.0

    if badge is BadgeType.NO_NADES:
        nades_per_match = (
            inp.total_he_thrown + inp.total_flashes_thrown
            + inp.total_smokes_thrown + inp.total_molotovs_thrown
        ) / m
        return nades_per_match <= 5

    if badge is BadgeType.THE_RENEGADE:
        team_harm = (
            inp.total_teammates_flashed
            + inp.team_kill_count
            + inp.team_damage_high_count
            + inp.team_flash_long_count
        )
        return (team_harm / m) >= 8

    if badge is BadgeType.THE_CLOWN:
        return (inp.self_lowlight_count / m) >= 0.5

    if badge is BadgeType.THE_INVESTOR:
        if inp.rounds_played <= 0 or inp.equipment_value_spent <= 0:
            # Either no rounds tracked or economy data missing — don't fire.
            return False
        # Avg buy ≤ $700/round. Calibrated against the current corpus where
        # losing-side perma-ecos drag everyone's avg well below traditional
        # CS averages (~$3000-4000/round in balanced play). Tune up as the
        # corpus grows toward balanced matches.
        return (inp.equipment_value_spent / inp.rounds_played) <= 700

    if badge is BadgeType.MONEY_BURNER:
        # Opposite end of the economy axis from The Investor: spends like a
        # full-buyer (avg ≥ $3000/round) but converts at sub-Damage-Dealer
        # ADR (≤ 60). Requires both signals to avoid firing on perma-ecos
        # who happen to land few hits.
        if inp.rounds_played <= 0 or inp.equipment_value_spent <= 0:
            return False
        avg_buy = inp.equipment_value_spent / inp.rounds_played
        adr = inp.total_damage_dealt / inp.rounds_played
        return avg_buy >= 3000 and adr <= 60

    # --- v2 quick wins (existing data) ---

    if badge is BadgeType.DAMAGE_DEALER:
        # ADR = damage / rounds. We approximate by total_damage / rounds_played.
        if inp.rounds_played <= 0:
            return False
        return (inp.total_damage_dealt / inp.rounds_played) >= 80

    if badge is BadgeType.ENTRY_FRAGGER:
        # Tightened from 12% to 18%. 12% was below the friend-group
        # median; 18% picks out only the most frequent entry fraggers.
        if inp.total_kills < 30 or inp.total_opening_kills < 10:
            return False
        return (inp.total_opening_kills / inp.total_kills) >= 0.18

    if badge is BadgeType.CLUTCH_MINISTER:
        # Converted to per-match rate. 0.3 clutches/match = roughly one
        # clutch every 3-4 matches, top-tier carry territory.
        return (inp.total_clutches_won / m) >= 0.3

    if badge is BadgeType.PSYCHIC:
        # Per-match rate. 1.2 smoke kills/match = consistent through-smoke
        # output, not just one lucky pre-fire.
        return (inp.total_smoke_kills / m) >= 1.2

    if badge is BadgeType.PISTOL_PETE:
        return (inp.total_pistol_round_kills / m) >= 2.5

    # --- v2 per-weapon ---

    if badge is BadgeType.SNIPER:
        if inp.total_kills < 30 or inp.awp_kills < 10:
            return False
        return (inp.awp_kills / inp.total_kills) >= 0.25

    if badge is BadgeType.SHOTGUN_GOBLIN:
        # min_matches=5 on the META entry filters out small-sample players.
        return (inp.shotgun_kills / m) >= 1.0

    # --- v2 new-data ---

    if badge is BadgeType.THE_DEFUSER:
        # 3+ defuses, ≥20% of defuse-eligible CT rounds.
        if inp.total_defuses < 3 or inp.ct_rounds_with_defuse <= 0:
            return False
        return (inp.total_defuses / inp.ct_rounds_with_defuse) >= 0.20

    if badge is BadgeType.SUGAR_DADDY:
        # Per-match rate. drops.py uses per-round owner tracking +
        # single-credit-per-purchase-chain. Even so, weapon pickups after
        # the original buyer dies inflate counts a bit. Empirically the
        # friend-group spread is 2.0-4.2 drops/match; threshold 4 catches
        # only the genuine high-volume droppers.
        return (inp.total_weapons_dropped_to_teammates / m) >= 4

    if badge is BadgeType.NO_KIT:
        # CT side, low kit-purchase rate. Needs enough CT rounds AND some
        # evidence the kit/defuse data is populated for this player — if
        # both `total_defuse_kits_purchased` and `total_defuses` are zero,
        # we're likely missing the data, not observing a real "no kit"
        # pattern.
        if inp.ct_rounds < 10:
            return False
        if inp.total_defuse_kits_purchased == 0 and inp.total_defuses == 0:
            return False
        return (inp.total_defuse_kits_purchased / inp.ct_rounds) < 0.10

    if badge is BadgeType.ANCIENT_ONE:
        # Avg seconds alive per ROUND ≥ 70. Per-round normalises across
        # match lengths (regulation vs OT); per-match would be misleading.
        # A typical CS round runs 90-115s; 70s+ alive on average means the
        # player outlasts most of the action. Calibrated against the
        # current corpus (median ~68s/round) so only the genuine survivors
        # qualify.
        if inp.rounds_played <= 0:
            return False
        return (inp.total_seconds_alive / inp.rounds_played) >= 70

    if badge is BadgeType.C4_COURIER:
        # 5+ plants, ≥20% of rounds-with-plant.
        if inp.total_plants < 5 or inp.rounds_with_plant <= 0:
            return False
        return (inp.total_plants / inp.rounds_with_plant) >= 0.20

    # Defensive — caught by the import-time completeness check below.
    return False


# Import-time guard: every enum member must have a META entry AND a
# qualifier branch. The completeness check covers META; the qualifier
# branches are exercised by tests.
def _check_completeness() -> None:
    missing = set(BadgeType) - set(META)
    if missing:
        raise RuntimeError(
            f"badges.py: META is missing entries for {sorted(missing)}"
        )


_check_completeness()


__all__ = [
    "BadgeInput",
    "BadgeMeta",
    "BadgeType",
    "META",
    "Polarity",
    "compute_badges",
]
