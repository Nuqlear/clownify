"""Positive-polarity badges — qualifiers + thresholds + rules."""

from __future__ import annotations

from app.analysis.badges.types import BadgeInput, BadgeRule, BadgeType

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

DAMAGE_DEALER_ADR = 80
ENTRY_FRAGGER_MIN_TOTAL_KILLS = 30
ENTRY_FRAGGER_MIN_OPENING_KILLS = 10
# Tightened from 12% to 18%. 12% was below the friend-group median; 18%
# picks out only the most frequent entry fraggers.
ENTRY_FRAGGER_OPENING_RATIO = 0.18
# 0.3/match ≈ one clutch every 3-4 matches.
CLUTCH_MINISTER_PER_MATCH = 0.3
# 1.2/match = consistent through-smoke output, not just one lucky pre-fire.
PSYCHIC_PER_MATCH = 1.2
PISTOL_PETE_PER_MATCH = 2.5

SNIPER_MIN_TOTAL_KILLS = 30
SNIPER_MIN_AWP_KILLS = 10
SNIPER_AWP_RATIO = 0.25
SHOTGUN_GOBLIN_KILLS_PER_MATCH = 1.0

THE_DEFUSER_MIN_DEFUSES = 3
THE_DEFUSER_RATIO = 0.20
# drops.py uses per-round owner tracking + single-credit per-purchase-chain.
# Friend-group spread is 2.0-4.2 drops/match; threshold 4 catches only the
# genuine high-volume droppers.
SUGAR_DADDY_PER_MATCH = 4


def _q_bomberman(i: BadgeInput) -> bool:
    return (i.total_util_damage / i.matches) >= BOMBERMAN_UTIL_DAMAGE_PER_MATCH


def _q_the_flash(i: BadgeInput) -> bool:
    """Effective volume — enemies actually blinded per match.

    Switched from raw throws (≥ 12/match) because volume alone rewarded
    spam: a flash that doesn't blind anyone shouldn't count. Calibrated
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


def _q_sniper(i: BadgeInput) -> bool:
    if i.total_kills < SNIPER_MIN_TOTAL_KILLS or i.awp_kills < SNIPER_MIN_AWP_KILLS:
        return False
    return (i.awp_kills / i.total_kills) >= SNIPER_AWP_RATIO


def _q_shotgun_goblin(i: BadgeInput) -> bool:
    return (i.shotgun_kills / i.matches) >= SHOTGUN_GOBLIN_KILLS_PER_MATCH


def _q_the_defuser(i: BadgeInput) -> bool:
    if i.total_defuses < THE_DEFUSER_MIN_DEFUSES or i.ct_rounds_with_defuse <= 0:
        return False
    return (i.total_defuses / i.ct_rounds_with_defuse) >= THE_DEFUSER_RATIO


def _q_sugar_daddy(i: BadgeInput) -> bool:
    return (i.total_weapons_dropped_to_teammates / i.matches) >= SUGAR_DADDY_PER_MATCH


RULES: dict[BadgeType, BadgeRule] = {
    BadgeType.BOMBERMAN: BadgeRule(
        BadgeType.BOMBERMAN,
        "Bomberman",
        "Significant grenade and molotov damage per match.",
        "positive",
        _q_bomberman,
    ),
    BadgeType.THE_FLASH: BadgeRule(
        BadgeType.THE_FLASH,
        "The Flash",
        "Frequently blinds enemies with flashbangs.",
        "positive",
        _q_the_flash,
    ),
    BadgeType.THE_TRADER: BadgeRule(
        BadgeType.THE_TRADER,
        "The Trader",
        "A sizeable share of their kills are trade frags.",
        "positive",
        _q_the_trader,
    ),
    BadgeType.KNIFE_MANIAC: BadgeRule(
        BadgeType.KNIFE_MANIAC,
        "Knife Maniac",
        "Goes for the knife — and lands it.",
        "positive",
        _q_knife_maniac,
    ),
    BadgeType.HEADHUNTER: BadgeRule(
        BadgeType.HEADHUNTER,
        "Headhunter",
        "Most of their kills are headshots.",
        "positive",
        _q_headhunter,
    ),
    BadgeType.LURKER: BadgeRule(
        BadgeType.LURKER,
        "Lurker",
        "Rarely takes the opening duel, but still racks up frags.",
        "positive",
        _q_lurker,
    ),
    BadgeType.DAMAGE_DEALER: BadgeRule(
        BadgeType.DAMAGE_DEALER,
        "Damage Dealer",
        "Consistent damage output per round.",
        "positive",
        _q_damage_dealer,
    ),
    BadgeType.ENTRY_FRAGGER: BadgeRule(
        BadgeType.ENTRY_FRAGGER,
        "Entry Fragger",
        "Takes the first peek on a sizeable share of their kills.",
        "positive",
        _q_entry_fragger,
    ),
    BadgeType.CLUTCH_MINISTER: BadgeRule(
        BadgeType.CLUTCH_MINISTER,
        "Clutch Minister",
        "Wins clutches at a high rate.",
        "positive",
        _q_clutch_minister,
    ),
    BadgeType.PSYCHIC: BadgeRule(
        BadgeType.PSYCHIC,
        "Psychic",
        "Reads through smokes — frequent through-smoke kills.",
        "positive",
        _q_psychic,
    ),
    BadgeType.PISTOL_PETE: BadgeRule(
        BadgeType.PISTOL_PETE,
        "Pistol Pete",
        "Crushes pistol rounds.",
        "positive",
        _q_pistol_pete,
    ),
    BadgeType.SNIPER: BadgeRule(
        BadgeType.SNIPER,
        "Sniper",
        "A sizeable share of their kills come from the AWP.",
        "positive",
        _q_sniper,
    ),
    BadgeType.SHOTGUN_GOBLIN: BadgeRule(
        BadgeType.SHOTGUN_GOBLIN,
        "Shotgun Goblin",
        "Lands shotgun frags more often than most.",
        "positive",
        _q_shotgun_goblin,
    ),
    BadgeType.THE_DEFUSER: BadgeRule(
        BadgeType.THE_DEFUSER,
        "The Defuser",
        "Often the one defusing when CTs save the round.",
        "positive",
        _q_the_defuser,
    ),
    BadgeType.SUGAR_DADDY: BadgeRule(
        BadgeType.SUGAR_DADDY,
        "Sugar Daddy",
        "Drops weapons for teammates more than most.",
        "positive",
        _q_sugar_daddy,
    ),
}


__all__ = ["RULES"]
