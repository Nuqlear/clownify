"""Fetch + transform the live CS2 skin catalog from public sources.

Pulls the current skin list (ByMykel/CSGO-API) and Steam Community Market
prices (ByMykel/counter-strike-price-tracker) over HTTP and joins them into
catalog rows — weapon defindex + paint kit + display name + internal tier +
per-wear prices — so the seed job stays in sync with the *actual* current
data rather than a frozen snapshot. Prices are stored in integer **USD cents**
(the tracker already reports cents), so the whole economy keeps cent precision
without float money; the UI formats them as ``X.XX``.

Network egress is required (same as the Steam ingest path). On a transform
the rows carry everything ``skin_catalog`` needs; no file artifact is pinned.
"""

from __future__ import annotations

import statistics
from typing import Any

import httpx

from app.skins.catalog import tier_for

SKINS_URL = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/en/skins.json"
STICKERS_URL = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/en/stickers.json"
PRICES_URL = (
    "https://raw.githubusercontent.com/ByMykel/counter-strike-price-tracker/main/static/latest.json"
)

# Stickers (and other non-weapon items) ride in the catalog under this sentinel
# weapon defindex — real weapons start at 1, so it never collides, and the
# in-match plugin / equip flow treat defindex 0 as "not a weapon skin".
STICKER_DEFINDEX = 0

# Wear bucket → the market-hash-name suffix used by the price tracker.
_WEAR_KEYS = [
    ("FN", "(Factory New)"),
    ("MW", "(Minimal Wear)"),
    ("FT", "(Field-Tested)"),
    ("WW", "(Well-Worn)"),
    ("BS", "(Battle-Scarred)"),
]
# Reference-price preference (Field-Tested first — the quoted "the" price).
_REF_ORDER = ["FT", "MW", "FN", "WW", "BS"]

# Manual reference prices (USD cents) for grails that sell *above Steam's
# market cap* — they have no Steam Community Market listing, so the price
# tracker never returns a value for them and no data-driven estimate is
# possible. Keyed by the source `name` (exactly as ByMykel reports it,
# including any ★). Applied only when the item has no market price, ahead of
# the finish-factor / median fallback. Static, hand-maintained; revisit if the
# real market moves a lot. Knife Dopplers/Fades are intentionally absent — the
# finish-factor estimate already lands near market for those.
_PRICE_OVERRIDES: dict[str, int] = {
    "AWP | Dragon Lore": 1_000_000,
    "AWP | Gungnir": 1_000_000,
    "AWP | The Prince": 500_000,
    "AWP | Desert Hydra": 450_000,
    "AWP | Medusa": 400_000,
    "AK-47 | Wild Lotus": 400_000,
    "M4A4 | Howl": 250_000,
    "M4A1-S | Knight": 250_000,
    "Glock-18 | Fade": 120_000,
    "M4A1-S | Hot Rod": 50_000,
    "Negev | Mjölnir": 5_000,
    "MP9 | Wild Lily": 3_000,
    "MP5-SD | Lab Rats": 1_000,
    "★ Sport Gloves | Pandora's Box": 300_000,
    "★ Sport Gloves | Hedge Maze": 250_000,
}


def _cents(value: float) -> int:
    # Tracker values are already in cents; floor at 1¢ so nothing is free.
    return max(1, round(value))


async def fetch_catalog_rows(*, timeout: float = 90.0) -> list[dict[str, Any]]:
    """Fetch the live skin + sticker + price data and return catalog rows."""
    async with httpx.AsyncClient(timeout=timeout) as client:
        skins_resp = await client.get(SKINS_URL)
        skins_resp.raise_for_status()
        stickers_resp = await client.get(STICKERS_URL)
        stickers_resp.raise_for_status()
        prices_resp = await client.get(PRICES_URL)
        prices_resp.raise_for_status()
    skins: list[dict[str, Any]] = skins_resp.json()
    stickers: list[dict[str, Any]] = stickers_resp.json()
    prices: dict[str, Any] = prices_resp.json().get("prices", {})
    return _build_rows(skins, prices) + _build_sticker_rows(stickers, prices)


def _build_sticker_rows(
    stickers: list[dict[str, Any]], prices: dict[str, Any]
) -> list[dict[str, Any]]:
    """Stickers as catalog rows (weapon_defindex=0, tier 1, no wear). Only the
    ones with a real market price — they're the cheap case filler / sellables."""
    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    for s in stickers:
        di = s.get("def_index")
        name = s.get("name")
        if di is None or name is None or int(di) in seen:
            continue
        v = prices.get(name)
        if not isinstance(v, (int, float)) or v <= 0:
            continue
        seen.add(int(di))
        rows.append(
            {
                "weapon_defindex": STICKER_DEFINDEX,
                "weapon_name": "Sticker",
                "paint_kit_id": int(di),
                "display_name": str(name)[:128],
                "rarity": str((s.get("rarity") or {}).get("name", "Sticker"))[:32],
                "tier": 1,
                "wear_prices": {},
                "image_url": s.get("image"),
                "min_float": 0.0,
                "max_float": 0.0,
                "legacy_model": False,
                "price": _cents(v),
            }
        )
    return rows


def _build_rows(skins: list[dict[str, Any]], prices: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()
    for e in skins:
        weapon = e.get("weapon") or {}
        wid = weapon.get("weapon_id")
        pi = e.get("paint_index")
        if not wid or pi is None or pi == "0":
            continue  # vanilla / non-paintable
        try:
            paint = int(pi)
        except (TypeError, ValueError):
            continue
        key = (int(wid), paint)
        if key in seen:
            continue
        seen.add(key)

        name = str(e.get("name", ""))
        finish = name.split(" | ", 1)[1] if " | " in name else None
        wear_prices: dict[str, int] = {}
        for bucket, suffix in _WEAR_KEYS:
            v = prices.get(f"{name} {suffix}")
            if isinstance(v, (int, float)) and v > 0:
                wear_prices[bucket] = _cents(v)
        if not wear_prices:  # gloves/knives sometimes lack a wear suffix
            v = prices.get(name)
            if isinstance(v, (int, float)) and v > 0:
                wear_prices = {"FT": _cents(v)}

        rarity_id = (e.get("rarity") or {}).get("id", "")
        category = (e.get("category") or {}).get("name", "")
        ref = next((wear_prices[b] for b in _REF_ORDER if b in wear_prices), None)
        rows.append(
            {
                "weapon_defindex": int(wid),
                "weapon_name": str(weapon.get("name", ""))[:64],
                "paint_kit_id": paint,
                "display_name": name[:128],
                "rarity": str((e.get("rarity") or {}).get("name", ""))[:32],
                "tier": tier_for(rarity_id, category),
                "wear_prices": wear_prices,
                "image_url": e.get("image"),
                "min_float": float(e.get("min_float", 0.0)),
                "max_float": float(e.get("max_float", 1.0)),
                "legacy_model": bool(e.get("legacy_model", False)),
                "_ref": ref,
                "_rarity_id": rarity_id,
                "_finish": finish,
            }
        )

    # Reference price: a skin's own FT/nearest value. Some skins are absent from
    # the tracker entirely — notably the top-end Butterfly/Karambit Dopplers &
    # Fades, which have no Steam-market listing at all. For those we estimate.
    def _medians(key: str) -> dict[str, int]:
        acc: dict[str, list[int]] = {}
        for r in rows:
            if r["_ref"] is not None:
                acc.setdefault(r[key], []).append(r["_ref"])
        return {k: max(1, round(statistics.median(v))) for k, v in acc.items()}

    weapon_median = _medians("weapon_name")
    rarity_median = _medians("_rarity_id")
    all_refs = [r["_ref"] for r in rows if r["_ref"] is not None]
    global_median = max(1, round(statistics.median(all_refs))) if all_refs else 1

    # Finish-relative factor: how a finish typically prices vs its weapon's
    # median skin, scoped per tier so a knife Fade is calibrated against other
    # knife finishes (tier 7), not gun Fades. Lets an unpriced Butterfly Fade be
    # valued as (Butterfly median) × (Fade's cross-knife premium) — landing near
    # real market — instead of flattened to the weapon-wide median.
    finish_ratios: dict[tuple[int, str], list[float]] = {}
    for r in rows:
        wm = weapon_median.get(r["weapon_name"])
        if r["_ref"] is not None and r["_finish"] and wm:
            finish_ratios.setdefault((r["tier"], r["_finish"]), []).append(r["_ref"] / wm)
    finish_factor = {k: statistics.median(v) for k, v in finish_ratios.items()}

    for r in rows:
        if r["_ref"] is not None:
            r["price"] = r["_ref"]
        elif r["display_name"] in _PRICE_OVERRIDES:
            r["price"] = _PRICE_OVERRIDES[r["display_name"]]
        else:
            wm = weapon_median.get(r["weapon_name"])
            factor = finish_factor.get((r["tier"], r["_finish"]))
            if wm is not None and factor is not None:
                r["price"] = max(1, round(wm * factor))
            else:
                r["price"] = weapon_median.get(
                    r["weapon_name"], rarity_median.get(r["_rarity_id"], global_median)
                )
        del r["_ref"]
        del r["_rarity_id"]
        del r["_finish"]
    return rows
