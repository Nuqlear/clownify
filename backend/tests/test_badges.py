"""Unit tests for ``app.analysis.badges`` — one positive + one negative
``BadgeInput`` per badge."""

from __future__ import annotations

from dataclasses import replace

from app.analysis.badges import BadgeInput, BadgeType, compute_badges


# Baseline: a player with 4 matches, nothing remarkable. Every test starts
# from this and tweaks one or two fields to trigger / not-trigger a badge.
BASE = BadgeInput(
    matches=4,
    rounds_played=4 * 22,  # ~22 rounds per match
    total_kills=60,
    total_deaths=60,
    total_headshot_kills=24,  # 40% HS
    total_util_damage=80,  # 20/match
    total_flashes_thrown=8,  # 2/match
    total_enemies_flashed=4,  # 1/match
    total_teammates_flashed=4,  # 1/match
    total_he_thrown=8,
    total_smokes_thrown=8,
    total_molotovs_thrown=8,
    total_knife_kills=0,
    total_opening_kills=8,  # 13% of 60 kills — entry-flex shape
    total_trade_kills=6,  # 10% trade rate
    equipment_value_spent=4 * 22 * 4000,  # 4000/round avg buy
    zero_damage_rounds=1,  # 0.25/match
    team_kill_count=0,
    team_damage_high_count=0,
    team_flash_long_count=0,
    self_lowlight_count=0,
)


def _earns(inp: BadgeInput, badge: BadgeType) -> bool:
    return badge in compute_badges(inp)


# ------------------------------------------------------------------ BOMBERMAN


def test_bomberman_fires_for_high_util_damage() -> None:
    inp = replace(BASE, total_util_damage=500)  # 125/match
    assert _earns(inp, BadgeType.BOMBERMAN)


def test_bomberman_not_fired_for_baseline_util() -> None:
    assert not _earns(BASE, BadgeType.BOMBERMAN)


# ------------------------------------------------------------------ THE_FLASH


def test_the_flash_fires_for_effective_blinds() -> None:
    # 4 matches × 10 = 40 blinds — at threshold
    inp = replace(BASE, total_enemies_flashed=44)
    assert _earns(inp, BadgeType.THE_FLASH)


def test_the_flash_skipped_below_threshold() -> None:
    # 4 matches × 8 = 32 blinds — under 10/match threshold
    inp = replace(BASE, total_enemies_flashed=32)
    assert not _earns(inp, BadgeType.THE_FLASH)


def test_the_flash_skipped_for_volume_without_effect() -> None:
    # Spamming flashes that never blind anyone shouldn't earn the badge.
    inp = replace(BASE, total_flashes_thrown=200, total_enemies_flashed=4)
    assert not _earns(inp, BadgeType.THE_FLASH)


# ------------------------------------------------------------------ THE_TRADER


def test_the_trader_fires_for_high_trade_ratio() -> None:
    inp = replace(BASE, total_trade_kills=20)  # 33% of 60
    assert _earns(inp, BadgeType.THE_TRADER)


def test_the_trader_skipped_if_total_kills_too_low() -> None:
    inp = replace(BASE, total_kills=20, total_trade_kills=10)  # 50% but low volume
    assert not _earns(inp, BadgeType.THE_TRADER)


# ------------------------------------------------------------------ KNIFE_MANIAC


def test_knife_maniac_fires_for_high_rate() -> None:
    # 4 matches × 0.15 = 0.6 → integer 1 kill is below threshold,
    # but 4 matches × 0.1 = 0.4. Need ≥1 kill across 4 matches to round to
    # ≥0.1/match (1/4 = 0.25). Use 2 kills = 0.5/match.
    inp = replace(BASE, total_knife_kills=2)
    assert _earns(inp, BadgeType.KNIFE_MANIAC)


def test_knife_maniac_not_fired_for_zero_knife_kills() -> None:
    assert not _earns(BASE, BadgeType.KNIFE_MANIAC)


# ------------------------------------------------------------------ HEADHUNTER


def test_headhunter_fires_at_60_hs_pct() -> None:
    inp = replace(BASE, total_headshot_kills=37)  # 61.6%
    assert _earns(inp, BadgeType.HEADHUNTER)


def test_headhunter_skipped_below_threshold() -> None:
    inp = replace(BASE, total_headshot_kills=30)  # 50%
    assert not _earns(inp, BadgeType.HEADHUNTER)


# ------------------------------------------------------------------ LURKER


def test_lurker_fires_for_low_entry_rate_and_decent_volume() -> None:
    inp = replace(BASE, total_opening_kills=6, total_kills=80)  # 7.5%, ≥30 kills
    assert _earns(inp, BadgeType.LURKER)


def test_lurker_skipped_for_entry_fragger() -> None:
    inp = replace(BASE, total_opening_kills=15, total_kills=60)  # 25%
    assert not _earns(inp, BadgeType.LURKER)


# ------------------------------------------------------------------ PACIFIST


def test_pacifist_fires_for_high_zd_rate() -> None:
    # 4 matches × 1.0 = 4 ZD rounds. At threshold.
    inp = replace(BASE, zero_damage_rounds=4)
    assert _earns(inp, BadgeType.PACIFIST)


def test_pacifist_skipped_below_threshold() -> None:
    # 4 matches × 0.75 = 3 ZD rounds. Under 1.0/match threshold.
    inp = replace(BASE, zero_damage_rounds=3)
    assert not _earns(inp, BadgeType.PACIFIST)


# ------------------------------------------------------------------ NO_NADES


def test_no_nades_fires_for_low_thrown_count() -> None:
    inp = replace(BASE, total_he_thrown=2, total_smokes_thrown=2, total_molotovs_thrown=2, total_flashes_thrown=4)  # 2.5/match
    assert _earns(inp, BadgeType.NO_NADES)


def test_no_nades_skipped_for_normal_buyer() -> None:
    # BASE throws 32 nades/4 matches = 8/match → above threshold
    assert not _earns(BASE, BadgeType.NO_NADES)


# ------------------------------------------------------------------ THE_RENEGADE


def test_the_renegade_fires_for_team_harm_volume() -> None:
    # 4 matches × 8 = 32 team-harm events. At threshold.
    inp = replace(BASE, total_teammates_flashed=32)
    assert _earns(inp, BadgeType.THE_RENEGADE)


def test_the_renegade_not_fired_below_threshold() -> None:
    # 28 team-harm = 7/match, below 8/match threshold
    inp = replace(BASE, total_teammates_flashed=28)
    assert not _earns(inp, BadgeType.THE_RENEGADE)


# ------------------------------------------------------------------ THE_CLOWN


def test_the_clown_fires_for_high_self_lowlight_rate() -> None:
    # 4 matches × 0.5 = 2 self-lowlights. At threshold.
    inp = replace(BASE, self_lowlight_count=2)
    assert _earns(inp, BadgeType.THE_CLOWN)


def test_the_clown_not_fired_below_rate() -> None:
    # 1 self-lowlight in 4 matches = 0.25/match, below 0.5/match.
    inp = replace(BASE, self_lowlight_count=1)
    assert not _earns(inp, BadgeType.THE_CLOWN)


# ------------------------------------------------------------------ THE_INVESTOR


def test_the_investor_fires_for_low_avg_buy() -> None:
    # 500/round average — well below threshold
    inp = replace(BASE, equipment_value_spent=BASE.rounds_played * 500)
    assert _earns(inp, BadgeType.THE_INVESTOR)


def test_the_investor_skipped_for_normal_buyer() -> None:
    # BASE is 4000/round avg
    assert not _earns(BASE, BadgeType.THE_INVESTOR)


def test_the_investor_skipped_just_above_threshold() -> None:
    # 800/round — above 700 threshold
    inp = replace(BASE, equipment_value_spent=BASE.rounds_played * 800)
    assert not _earns(inp, BadgeType.THE_INVESTOR)


def test_the_investor_skipped_when_economy_data_missing() -> None:
    # equipment_value_spent=0 means the economy aggregation didn't run
    inp = replace(BASE, equipment_value_spent=0)
    assert not _earns(inp, BadgeType.THE_INVESTOR)


# ------------------------------------------------------------------ MONEY_BURNER


def test_money_burner_fires_for_high_buy_low_adr() -> None:
    # 4000/round buy (from BASE) and 88 rounds × 50 dmg = 4400 → ADR 50.
    inp = replace(BASE, total_damage_dealt=4400)
    assert _earns(inp, BadgeType.MONEY_BURNER)


def test_money_burner_skipped_for_low_buy() -> None:
    # 2000/round buy is below the 3000 floor — that's The Investor territory.
    inp = replace(
        BASE,
        equipment_value_spent=BASE.rounds_played * 2000,
        total_damage_dealt=4400,
    )
    assert not _earns(inp, BadgeType.MONEY_BURNER)


def test_money_burner_skipped_when_adr_above_threshold() -> None:
    # 4000/round buy but ADR 80 (= 88 × 80 = 7040 dmg). They're converting.
    inp = replace(BASE, total_damage_dealt=7040)
    assert not _earns(inp, BadgeType.MONEY_BURNER)


def test_money_burner_skipped_when_economy_data_missing() -> None:
    inp = replace(BASE, equipment_value_spent=0, total_damage_dealt=4400)
    assert not _earns(inp, BadgeType.MONEY_BURNER)


# ------------------------------------------------------------------ eligibility


def test_no_badges_below_min_matches() -> None:
    # Below the default min_matches=2, even an extreme stat doesn't earn.
    inp = replace(BASE, matches=1, total_util_damage=500)
    assert compute_badges(inp) == []


def test_output_ordered_by_polarity() -> None:
    """Positive → neutral → lowlight is the guaranteed order so the UI
    can render chips in a stable, predictable sequence."""
    # Set up an input that qualifies for badges across all three polarities.
    inp = replace(
        BASE,
        # Positive: bomberman
        total_util_damage=500,
        # Positive: psychic
        total_smoke_kills=5,
        # Lowlight: pacifist
        zero_damage_rounds=2,
        # Neutral: ancient_one (≥60s/round on 88 rounds = ≥5280s)
        total_seconds_alive=6160,
        rounds_played=88,
    )
    out = compute_badges(inp)
    # Extract the polarities in output order.
    from app.analysis.badges import META
    polarities = [META[b].polarity for b in out]
    # Walk the list; once we leave "positive" we never return to it, etc.
    seen_neutral = False
    seen_lowlight = False
    for p in polarities:
        if p == "lowlight":
            seen_lowlight = True
        elif p == "neutral":
            if seen_lowlight:
                raise AssertionError(f"neutral after lowlight in {polarities}")
            seen_neutral = True
        elif p == "positive":
            if seen_neutral or seen_lowlight:
                raise AssertionError(f"positive after neutral/lowlight in {polarities}")


# =========================================================================
# v2 — new badges
# =========================================================================


def test_damage_dealer_fires_for_high_adr() -> None:
    # ADR = damage / rounds. 8000 dmg / 88 rounds ≈ 91 ADR.
    inp = replace(BASE, total_damage_dealt=8000)
    assert _earns(inp, BadgeType.DAMAGE_DEALER)


def test_damage_dealer_skipped_below_threshold() -> None:
    # 5000 / 88 ≈ 57 ADR — under 80.
    inp = replace(BASE, total_damage_dealt=5000)
    assert not _earns(inp, BadgeType.DAMAGE_DEALER)


def test_entry_fragger_fires_for_high_opening_share() -> None:
    inp = replace(BASE, total_kills=80, total_opening_kills=16)  # 20%
    assert _earns(inp, BadgeType.ENTRY_FRAGGER)


def test_entry_fragger_skipped_when_under_share_threshold() -> None:
    # 15% share, above min_volume but below 18% rate threshold
    inp = replace(BASE, total_kills=80, total_opening_kills=12)
    assert not _earns(inp, BadgeType.ENTRY_FRAGGER)


def test_entry_fragger_skipped_when_under_volume() -> None:
    # 18%+ share but only 5 opening kills — under min_opening_kills.
    inp = replace(BASE, total_kills=25, total_opening_kills=5)
    assert not _earns(inp, BadgeType.ENTRY_FRAGGER)


def test_clutch_minister_fires_above_rate() -> None:
    # 4 matches × 0.3 = 1.2 clutches. Use 2 = 0.5/match.
    inp = replace(BASE, total_clutches_won=2)
    assert _earns(inp, BadgeType.CLUTCH_MINISTER)


def test_clutch_minister_skipped_below_rate() -> None:
    # 1 clutch in 4 matches = 0.25/match, below 0.3 threshold.
    inp = replace(BASE, total_clutches_won=1)
    assert not _earns(inp, BadgeType.CLUTCH_MINISTER)


def test_psychic_fires_above_rate() -> None:
    # 4 matches × 1.2 = 4.8. Use 5 smoke kills = 1.25/match.
    inp = replace(BASE, total_smoke_kills=5)
    assert _earns(inp, BadgeType.PSYCHIC)


def test_psychic_skipped_below_rate() -> None:
    # 4 matches × 1.0 = 4. Use 4 smoke kills = 1.0/match.
    inp = replace(BASE, total_smoke_kills=4)
    assert not _earns(inp, BadgeType.PSYCHIC)


def test_pistol_pete_fires_above_rate() -> None:
    # 4 matches × 2.5 = 10. Use 11 pistol kills = 2.75/match.
    inp = replace(BASE, total_pistol_round_kills=11)
    assert _earns(inp, BadgeType.PISTOL_PETE)


def test_pistol_pete_skipped_below_rate() -> None:
    # 9 pistol kills in 4 matches = 2.25/match, below 2.5.
    inp = replace(BASE, total_pistol_round_kills=9)
    assert not _earns(inp, BadgeType.PISTOL_PETE)


def test_sniper_fires_for_high_awp_share() -> None:
    inp = replace(BASE, total_kills=60, awp_kills=20)  # 33%
    assert _earns(inp, BadgeType.SNIPER)


def test_sniper_skipped_below_threshold() -> None:
    inp = replace(BASE, total_kills=60, awp_kills=5)  # 8%
    assert not _earns(inp, BadgeType.SNIPER)


def test_shotgun_goblin_fires_above_rate() -> None:
    # Need ≥5 matches (min_matches override). 5 × 1.0 = 5 shotgun kills.
    inp = replace(BASE, matches=5, shotgun_kills=6)  # 1.2/match
    assert _earns(inp, BadgeType.SHOTGUN_GOBLIN)


def test_shotgun_goblin_skipped_below_min_matches() -> None:
    # 4 matches isn't enough for shotgun_goblin (min 5).
    inp = replace(BASE, matches=4, shotgun_kills=10)  # 2.5/match but too few games
    assert not _earns(inp, BadgeType.SHOTGUN_GOBLIN)


def test_shotgun_goblin_skipped_below_rate() -> None:
    # 5 matches × 1.0 = 5. Use 4 kills = 0.8/match, below 1.0.
    inp = replace(BASE, matches=5, shotgun_kills=4)
    assert not _earns(inp, BadgeType.SHOTGUN_GOBLIN)


def test_the_defuser_fires_for_20pct_rate() -> None:
    # 4 defuses in 16 defuse-eligible rounds = 25%.
    inp = replace(BASE, total_defuses=4, ct_rounds_with_defuse=16)
    assert _earns(inp, BadgeType.THE_DEFUSER)


def test_the_defuser_skipped_for_low_rate() -> None:
    # 3 defuses in 25 rounds = 12%, below 20%.
    inp = replace(BASE, total_defuses=3, ct_rounds_with_defuse=25)
    assert not _earns(inp, BadgeType.THE_DEFUSER)


def test_sugar_daddy_fires_above_rate() -> None:
    # 4 matches × 4.0 = 16 drops at threshold.
    inp = replace(BASE, total_weapons_dropped_to_teammates=16)
    assert _earns(inp, BadgeType.SUGAR_DADDY)


def test_sugar_daddy_skipped_below_rate() -> None:
    # 15 drops in 4 matches = 3.75/match, below 4.0/match.
    inp = replace(BASE, total_weapons_dropped_to_teammates=15)
    assert not _earns(inp, BadgeType.SUGAR_DADDY)


def test_no_kit_fires_for_low_purchase_rate() -> None:
    # 1 kit in 20 CT rounds = 5% (< 10%). At least one defuse signals
    # that kit data is being tracked for this player.
    inp = replace(BASE, total_defuse_kits_purchased=1, ct_rounds=20, total_defuses=2)
    assert _earns(inp, BadgeType.NO_KIT)


def test_no_kit_skipped_below_min_ct_rounds() -> None:
    # Only 5 CT rounds — not enough sample.
    inp = replace(BASE, total_defuse_kits_purchased=0, ct_rounds=5)
    assert not _earns(inp, BadgeType.NO_KIT)


def test_no_kit_skipped_when_no_evidence_of_kit_data() -> None:
    # 0 kits + 0 defuses = likely data missing, not a real pattern.
    inp = replace(BASE, total_defuse_kits_purchased=0, ct_rounds=20, total_defuses=0)
    assert not _earns(inp, BadgeType.NO_KIT)


def test_no_kit_skipped_for_frequent_buyer() -> None:
    # 5 kits in 20 CT rounds = 25%.
    inp = replace(BASE, total_defuse_kits_purchased=5, ct_rounds=20, total_defuses=2)
    assert not _earns(inp, BadgeType.NO_KIT)


def test_ancient_one_fires_for_long_per_round_alive() -> None:
    # 88 rounds × 75 seconds = 6600 alive seconds. Avg 75s/round, above 70s threshold.
    inp = replace(BASE, total_seconds_alive=6600)
    assert _earns(inp, BadgeType.ANCIENT_ONE)


def test_ancient_one_skipped_below_threshold() -> None:
    # 88 rounds × 65 seconds = 5720. Avg 65s/round, below 70s threshold.
    inp = replace(BASE, total_seconds_alive=5720)
    assert not _earns(inp, BadgeType.ANCIENT_ONE)


def test_c4_courier_fires_for_20pct_plant_rate() -> None:
    # 6 plants in 25 rounds-with-plant = 24%.
    inp = replace(BASE, total_plants=6, rounds_with_plant=25)
    assert _earns(inp, BadgeType.C4_COURIER)


def test_c4_courier_skipped_below_volume() -> None:
    # 20%+ rate but only 3 plants — fails min volume.
    inp = replace(BASE, total_plants=3, rounds_with_plant=10)
    assert not _earns(inp, BadgeType.C4_COURIER)


def test_c4_courier_skipped_below_rate() -> None:
    # 5 plants in 50 rounds = 10%, below 20%.
    inp = replace(BASE, total_plants=5, rounds_with_plant=50)
    assert not _earns(inp, BadgeType.C4_COURIER)
