"""Pure skin-economy logic: tier mapping + auditable RNG."""

from __future__ import annotations

from app.skins.catalog import MAX_TIER, tier_for
from app.skins.pricing import instance_price, wear_bucket
from app.skins.rng import (
    roll_float,
    roll_pattern_seed,
    roll_wear,
    seed_hash,
    weighted_pick,
)
from app.skins.upgrade import upgrade_success_probability


def test_tier_for_guns_climb_by_rarity() -> None:
    assert tier_for("rarity_common_weapon", "Pistols") == 1
    assert tier_for("rarity_rare_weapon", "Rifles") == 3
    assert tier_for("rarity_ancient_weapon", "Rifles") == 6


def test_tier_for_knives_and_gloves_are_top_tier() -> None:
    # A knife's raw rarity is ancient (6) but it's a prestige prize → top.
    assert tier_for("rarity_ancient_weapon", "Knives") == MAX_TIER
    assert tier_for("rarity_ancient", "Gloves") == MAX_TIER
    assert tier_for("rarity_contraband_weapon", "Rifles") == MAX_TIER


def test_tier_for_unknown_rarity_defaults_low() -> None:
    assert tier_for("totally_unknown", "Pistols") == 1


def test_roll_float_is_deterministic_and_in_range() -> None:
    a = roll_float("deadbeef", 0)
    b = roll_float("deadbeef", 0)
    assert a == b
    assert 0.0 <= a < 1.0
    # Different nonces give different draws off the same seed.
    assert roll_float("deadbeef", 0) != roll_float("deadbeef", 1)


def test_weighted_pick_respects_thresholds() -> None:
    items = [("a", 1), ("b", 3)]  # total 4
    assert weighted_pick(items, 0.0) == "a"
    assert weighted_pick(items, 0.2) == "a"  # 0.8 < 1
    assert weighted_pick(items, 0.25) == "b"  # 1.0 not < 1
    assert weighted_pick(items, 0.99) == "b"


def test_roll_wear_within_bounds() -> None:
    assert roll_wear(0.1, 0.5, 0.0) == 0.1
    assert abs(roll_wear(0.1, 0.5, 1.0) - 0.5) < 1e-9
    mid = roll_wear(0.0, 1.0, 0.5)
    assert abs(mid - 0.5) < 1e-9


def test_roll_pattern_seed_range() -> None:
    assert roll_pattern_seed(0.0) == 0
    assert 0 <= roll_pattern_seed(0.999) <= 1000


def test_seed_hash_is_stable() -> None:
    assert seed_hash("abc") == seed_hash("abc")
    assert seed_hash("abc") != seed_hash("abd")


def test_wear_bucket_boundaries() -> None:
    assert wear_bucket(0.0) == "FN"
    assert wear_bucket(0.069) == "FN"
    assert wear_bucket(0.07) == "MW"
    assert wear_bucket(0.149) == "MW"
    assert wear_bucket(0.15) == "FT"
    assert wear_bucket(0.379) == "FT"
    assert wear_bucket(0.38) == "WW"
    assert wear_bucket(0.449) == "WW"
    assert wear_bucket(0.45) == "BS"
    assert wear_bucket(1.0) == "BS"


def test_instance_price_uses_wear_bucket_else_reference() -> None:
    wp = {"FN": 1800, "FT": 42}
    assert instance_price(wp, 0.01, 999) == 1800  # FN bucket
    assert instance_price(wp, 0.20, 999) == 42  # FT bucket
    assert instance_price(wp, 0.40, 999) == 999  # WW absent → reference
    assert instance_price({}, 0.2, 555) == 555  # no wear data → reference
    assert instance_price(None, 0.2, 555) == 555


def test_upgrade_probability_from_price_ratio() -> None:
    # Fair (edge 1.0): chance ≈ 1 / multiplier.
    assert upgrade_success_probability(100, 200, house_edge=1.0, max_probability=0.9) == 0.5
    assert upgrade_success_probability(100, 1000, house_edge=1.0, max_probability=0.9) == 0.1
    # Clamped to max for tiny jumps; house edge tightens it.
    assert upgrade_success_probability(100, 101, house_edge=1.0, max_probability=0.9) == 0.9
    assert upgrade_success_probability(100, 200, house_edge=2.0, max_probability=0.9) == 0.25
