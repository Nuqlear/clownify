"""Catalog row building from upstream skin + price data (pure, no network)."""

from __future__ import annotations

from typing import Any

from app.skins.dataset import _build_rows


def _skin(weapon_id: int, weapon_name: str, paint: int, name: str) -> dict[str, Any]:
    return {
        "weapon": {"weapon_id": weapon_id, "name": weapon_name},
        "paint_index": str(paint),
        "name": name,
        "rarity": {"id": "rarity_ancient_weapon", "name": "Covert"},
        "category": {"name": "Knives"},
        "image": None,
        "min_float": 0.0,
        "max_float": 1.0,
    }


def _by_name(rows: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next(r for r in rows if r["display_name"] == name)


def test_unpriced_finish_estimated_from_cross_knife_premium() -> None:
    # Two knives with both a baseline finish and a Fade priced establish the
    # Fade premium (1.5× the weapon median). A third knife's Fade is absent from
    # the tracker entirely (the Butterfly Doppler/Fade case).
    skins = [
        _skin(1, "Bayonet", 10, "★ Bayonet | Plain"),
        _skin(1, "Bayonet", 11, "★ Bayonet | Fade"),
        _skin(2, "M9 Bayonet", 20, "★ M9 Bayonet | Plain"),
        _skin(2, "M9 Bayonet", 21, "★ M9 Bayonet | Fade"),
        _skin(3, "Butterfly Knife", 30, "★ Butterfly Knife | Plain"),
        _skin(3, "Butterfly Knife", 31, "★ Butterfly Knife | Fade"),  # unpriced
    ]
    prices = {
        "★ Bayonet | Plain (Field-Tested)": 10000,
        "★ Bayonet | Fade (Field-Tested)": 30000,  # ratio 1.5 vs median 20000
        "★ M9 Bayonet | Plain (Field-Tested)": 20000,
        "★ M9 Bayonet | Fade (Field-Tested)": 60000,  # ratio 1.5 vs median 40000
        "★ Butterfly Knife | Plain (Field-Tested)": 50000,
    }

    rows = _build_rows(skins, prices)

    bfly_fade = _by_name(rows, "★ Butterfly Knife | Fade")
    # Butterfly median = 50000 (only Plain priced) × Fade factor 1.5 = 75000,
    # not the flat 50000 weapon-median fallback.
    assert bfly_fade["price"] == 75000
    # Still flagged as not-a-real-price (empty wear map) so it stays out of the
    # knife-jackpot pool in seed_cases.
    assert bfly_fade["wear_prices"] == {}


def test_unknown_finish_falls_back_to_weapon_median() -> None:
    skins = [
        _skin(3, "Butterfly Knife", 30, "★ Butterfly Knife | Plain"),
        _skin(3, "Butterfly Knife", 32, "★ Butterfly Knife | Mystery"),  # unpriced
    ]
    prices = {"★ Butterfly Knife | Plain (Field-Tested)": 50000}

    rows = _build_rows(skins, prices)

    # No other knife prices "Mystery" → no finish factor → weapon median.
    assert _by_name(rows, "★ Butterfly Knife | Mystery")["price"] == 50000


def test_priced_skin_keeps_its_own_wear_prices() -> None:
    skins = [_skin(1, "Bayonet", 11, "★ Bayonet | Fade")]
    prices = {
        "★ Bayonet | Fade (Factory New)": 40000,
        "★ Bayonet | Fade (Field-Tested)": 30000,
    }

    row = _by_name(_build_rows(skins, prices), "★ Bayonet | Fade")
    assert row["wear_prices"] == {"FN": 40000, "FT": 30000}
    assert row["price"] == 30000  # FT-preferred reference
