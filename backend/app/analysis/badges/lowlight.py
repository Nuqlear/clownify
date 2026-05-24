"""Lowlight-polarity badges — qualifiers + thresholds + rules."""

from __future__ import annotations

from app.analysis.badges.types import BadgeInput, BadgeRule, BadgeType

PACIFIST_ZERO_DAMAGE_ROUNDS_PER_MATCH = 1.0
NO_NADES_MAX_PER_MATCH = 5
THE_RENEGADE_TEAM_HARM_PER_MATCH = 8
THE_CLOWN_SELF_LOWLIGHT_PER_MATCH = 0.5
# Calibrated against the current corpus where losing-side perma-ecos drag
# everyone's avg buy well below traditional CS averages (~$3000-4000/round
# in balanced play).
THE_INVESTOR_MAX_AVG_BUY = 700
# Both signals required to avoid firing on perma-ecos.
MONEY_BURNER_MIN_AVG_BUY = 3000
MONEY_BURNER_MAX_ADR = 60

NO_KIT_MIN_CT_ROUNDS = 10
NO_KIT_RATIO = 0.10


def _q_pacifist(i: BadgeInput) -> bool:
    return (i.zero_damage_rounds / i.matches) >= PACIFIST_ZERO_DAMAGE_ROUNDS_PER_MATCH


def _q_no_nades(i: BadgeInput) -> bool:
    total = (
        i.total_he_thrown + i.total_flashes_thrown + i.total_smokes_thrown + i.total_molotovs_thrown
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
        return False
    return (i.equipment_value_spent / i.rounds_played) <= THE_INVESTOR_MAX_AVG_BUY


def _q_money_burner(i: BadgeInput) -> bool:
    if i.rounds_played <= 0 or i.equipment_value_spent <= 0:
        return False
    avg_buy = i.equipment_value_spent / i.rounds_played
    adr = i.total_damage_dealt / i.rounds_played
    return avg_buy >= MONEY_BURNER_MIN_AVG_BUY and adr <= MONEY_BURNER_MAX_ADR


def _q_no_kit(i: BadgeInput) -> bool:
    """CT side, rarely holds a defuse kit.

    The ratio is genuine kit-ownership rate now: rounds entered holding a
    kit over CT rounds played. Needs enough CT rounds AND some evidence kit
    data exists for this player. If both kit-rounds and defuses are zero,
    we're likely missing the data, not observing a real "no kit" pattern.
    """
    if i.ct_rounds < NO_KIT_MIN_CT_ROUNDS:
        return False
    if i.total_defuse_kit_rounds == 0 and i.total_defuses == 0:
        return False
    return (i.total_defuse_kit_rounds / i.ct_rounds) < NO_KIT_RATIO


RULES: dict[BadgeType, BadgeRule] = {
    BadgeType.PACIFIST: BadgeRule(
        BadgeType.PACIFIST,
        "Pacifist",
        "Frequently finishes a round without dealing damage.",
        "lowlight",
        _q_pacifist,
    ),
    BadgeType.NO_NADES: BadgeRule(
        BadgeType.NO_NADES,
        "No Nades",
        "Skimps on utility — barely throws grenades.",
        "lowlight",
        _q_no_nades,
    ),
    BadgeType.THE_RENEGADE: BadgeRule(
        BadgeType.THE_RENEGADE,
        "The Renegade",
        "Hurts teammates often — flashes, damage, or kills.",
        "lowlight",
        _q_the_renegade,
    ),
    BadgeType.THE_CLOWN: BadgeRule(
        BadgeType.THE_CLOWN,
        "The Clown",
        "Self-frags, fall deaths, and dying with a nade in hand.",
        "lowlight",
        _q_the_clown,
    ),
    BadgeType.THE_INVESTOR: BadgeRule(
        BadgeType.THE_INVESTOR,
        "The Investor",
        "Perma-saves more than they buy.",
        "lowlight",
        _q_the_investor,
    ),
    BadgeType.MONEY_BURNER: BadgeRule(
        BadgeType.MONEY_BURNER,
        "Money Burner",
        "Spends big every round and has little to show for it.",
        "lowlight",
        _q_money_burner,
    ),
    BadgeType.NO_KIT: BadgeRule(
        BadgeType.NO_KIT,
        "No Kit",
        "Rarely has a defuse kit on CT.",
        "lowlight",
        _q_no_kit,
    ),
}


__all__ = ["RULES"]
