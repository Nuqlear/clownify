"""Seed the skin catalog (auto) and the gambling cases (manual).

Two separate concerns:

* **Catalog** — fetched live from upstream and upserted idempotently. Run by
  the ``seed-skins`` Job on every boot (``python -m app.skins.seed``) so the
  catalog/prices stay in sync and a fresh DB repopulates automatically.

* **Cases** — deliberately *designed*, not filled with random items, so they
  don't belong in the background sync. Built once, manually
  (``python -m app.skins.seed --cases`` / ``make seed-cases``). Most cases have
  a hand-picked drop table — explicit ``names`` (one catalog item each), an
  optional ``pool`` (every item of a weapon, e.g. all Moto Gloves), and optional
  cheap ``trash`` filler. Per-item drop weights are *solved* (see
  ``_assign_weights``) so each case lands at its target ``roi``: cheap items
  common, pricey jackpots rare. ``djet`` keeps the legacy value-*bucket* form
  (see ``build_case_items``). Cases by theme:

    - djet        — coin-flip: ~half gloves worth ~2× the price, ~half worthless.
    - envy        — flashy knives/printstreams down to cheap rifles.
    - nuqlear     — a fade/doppler jackpot ladder + a couple of cheap duds.
    - kabal       — mining ($2): cheap shotguns, a rare Fade knife.
    - johnydillinger — high-roller ($500): all Moto Gloves.
    - rockinshock — machine guns ($5): Negevs + M249s.

Tiering lives in code (``app.skins.catalog``): guns climb by rarity (1–6),
knives/gloves/contraband are tier 7.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import async_session_maker
from app.models.skin_case import SkinCase, SkinCaseItem
from app.models.skin_catalog import SkinCatalog
from app.skins.dataset import fetch_catalog_rows

log = logging.getLogger(__name__)

_CHUNK = 500

# Cases. `djet` keeps the legacy value-*bucket* form (`build_case_items`): each
# bucket is `weight` (relative probability), a `[min_mult, max_mult]` value band
# × the case price, an item `count`, and optional `tier_min` / `stickers`; items
# are picked by nearest price to the band midpoint. Every other case has a
# hand-picked drop table (`build_predefined_items`): explicit `names` (one
# catalog item each, "Weapon | Finish"), an optional `pool` (every catalog item
# of a weapon — e.g. all Moto Gloves), and optional cheapest-N `trash` filler.
# Per-item weights for those are solved to hit `roi` (see `_assign_weights`).
# Prices in USD cents.
CASE_DESIGNS: list[dict[str, Any]] = [
    {
        "key": "djet",
        "name": "Djet Case",
        "price": 2500,  # $25
        # ~coin-flip: the cheapest gloves (~$50, a hard market floor ≈2× the
        # price) or a near-worthless sticker. Glove side ~47% (no solver here —
        # hand-weighted) so ROI lands ~98%, matching the other cases.
        "buckets": [
            {"weight": 47.4, "min_mult": 1.9, "max_mult": 2.1, "tier_min": 7, "count": 4},
            {"weight": 52.6, "min_mult": 0.0, "max_mult": 0.06, "stickers": True, "count": 5},
        ],
    },
    {
        "key": "envy",
        "name": "Envy Case",
        "price": 2500,  # $25
        "roi": 0.98,  # thin edge so the knife odds sit as high as <100% ROI allows
        "names": [
            "Butterfly Knife | Doppler",
            "Butterfly Knife | Gamma Doppler",
            "M9 Bayonet | Doppler",
            "M9 Bayonet | Gamma Doppler",
            "Karambit",
            "Karambit | Gamma Doppler",
            "AWP | Printstream",
            "M4A1-S | Printstream",
            "Glock-18 | Neo-Noir",
            "Glock-18 | Gold Toof",
            "AK-47 | Slate",
            "AK-47 | Frontside Misty",
            "M4A4 | Temukau",
            "M4A4 | Dragon King",
            "Desert Eagle | Printstream",
            "Desert Eagle | Conspiracy",
            "USP-S | Jawbreaker",
            "AWP | Chromatic Aberration",
            "AWP | Atheris",
            "AWP | Ice Coaled",
            "AWP | Hyper Beast",
            "AWP | Mortis",
        ],
    },
    {
        "key": "nuqlear",
        "name": "Nuqlear Case",
        "price": 2500,  # $25
        "roi": 0.98,  # thin edge so the cheap-trash duds hit as rarely as <100% ROI allows
        "names": [
            "Bayonet | Gamma Doppler",
            "Butterfly Knife | Freehand",
            "Falchion Knife | Fade",
            "AWP | Fade",
            "AWP | Chrome Cannon",
            "M4A1-S | Vaporwave",
            "AK-47 | Midnight Laminate",
            "Desert Eagle | Firebreathing",
            "USP-S | Cortex",
            "Glock-18 | Shinobu",
        ],
    },
    {
        "key": "kabal",
        "name": "Kabal Case",
        "price": 1000,  # $10
        "roi": 0.98,  # thin edge so the rare Fade-knife odds sit as high as <100% ROI allows
        # mining: dig through cheap shotguns for a rare Fade knife.
        "names": [
            "Butterfly Knife | Fade",
            "M9 Bayonet | Fade",
            "Bayonet | Fade",
            "Falchion Knife | Fade",
            "Skeleton Knife | Fade",
            "AWP | Fade",
            "Flip Knife | Fade",
            "Shadow Daggers | Fade",
        ],
        "trash": {"name_like": ["Nova", "XM1014", "MAG-7", "Sawed-Off"], "count": 10},
    },
    {
        "key": "johnydillinger",
        "name": "Johny Dillinger Case",
        "price": 15000,  # $150
        "roi": 0.98,
        "pool": {"name_like": ["Moto Gloves"]},  # every Moto Gloves finish
    },
    {
        "key": "rockinshock",
        "name": "Rockin Shock Case",
        "price": 500,  # $5
        "roi": 0.98,
        "pool": {"name_like": ["Negev", "M249"]},  # machine guns
    },
]


async def seed_catalog(db: AsyncSession, rows: list[dict[str, Any]]) -> int:
    """Idempotent upsert of catalog rows (keyed on weapon defindex + paint).
    Commits. Returns the number of rows processed."""
    for i in range(0, len(rows), _CHUNK):
        stmt = pg_insert(SkinCatalog).values(rows[i : i + _CHUNK])
        stmt = stmt.on_conflict_do_update(
            constraint="uq_skin_catalog_weapon_paintkit",
            set_={
                "weapon_name": stmt.excluded.weapon_name,
                "display_name": stmt.excluded.display_name,
                "rarity": stmt.excluded.rarity,
                "tier": stmt.excluded.tier,
                "price": stmt.excluded.price,
                "wear_prices": stmt.excluded.wear_prices,
                "image_url": stmt.excluded.image_url,
                "min_float": stmt.excluded.min_float,
                "max_float": stmt.excluded.max_float,
                "legacy_model": stmt.excluded.legacy_model,
            },
        )
        await db.execute(stmt)
    await db.commit()
    return len(rows)


CatalogRow = tuple[int, int, int, int, str, bool]
# (id, price, tier, weapon_defindex, display_name, has_real_price)


def build_case_items(catalog: list[CatalogRow], design: dict[str, Any]) -> list[dict[str, int]]:
    """Drop table for a legacy value-*bucket* case (``djet``).

    Each bucket is a ``stickers`` filler (weapon_defindex 0, cheapest first) or
    a value band: weapon skins at/above ``tier_min``, nearest to the band
    midpoint (``midpoint × price``). No item is reused across buckets; per-item
    weight = ``bucket_weight × 1000 / count``.
    """
    price = design["price"]
    used: set[int] = set()
    items: list[dict[str, int]] = []
    for b in design["buckets"]:
        if b.get("stickers"):
            pool = [c for c in catalog if c[3] == 0 and c[0] not in used]
            pool.sort(key=lambda c: (c[1], c[0]))
        else:
            tier_min = b.get("tier_min", 0)
            pool = [c for c in catalog if c[3] > 0 and c[2] >= tier_min and c[0] not in used]
            target = ((b["min_mult"] + b["max_mult"]) / 2) * price
            pool.sort(key=lambda c: (abs(c[1] - target), c[0]))
        chosen = pool[: b["count"]]
        if not chosen:
            continue
        per = max(1, round(b["weight"] * 1000 / len(chosen)))
        for c in chosen:
            used.add(c[0])
            items.append({"catalog_id": c[0], "weight": per})
    return items


def _weapon_of(display_name: str) -> str:
    """The weapon part of a ``"Weapon | Finish"`` display name, ★-stripped and
    lowercased (``"★ Moto Gloves | Boom!"`` → ``"moto gloves"``)."""
    return display_name.split(" | ", 1)[0].replace("★", "").strip().lower()


def _match_name(catalog: list[CatalogRow], pattern: str, used: set[int]) -> CatalogRow | None:
    """One catalog row for a ``"Weapon | Finish"`` (or bare ``"Weapon"``) pattern.

    Weapon matches exactly (★-stripped, case-insensitive); finish matches by
    exact name first, then substring — so ``"M9 Bayonet | Doppler"`` doesn't
    grab a *Gamma* Doppler, yet ``"M4A4 | Dragon King"`` still finds
    ``"龍王 (Dragon King)"``. Prefers a real-priced row, then the cheapest."""
    weapon, _, finish = pattern.partition(" | ")
    wl = weapon.replace("★", "").strip().lower()
    cands = [c for c in catalog if c[0] not in used and _weapon_of(c[4]) == wl]
    if finish:
        fl = finish.strip().lower()
        cands = [c for c in cands if c[4].split(" | ", 1)[-1].strip().lower() == fl] or [
            c for c in cands if fl in c[4].lower()
        ]
    if not cands:
        return None
    return min(cands, key=lambda c: (0 if c[5] else 1, c[1], c[0]))


def _match_pool(
    catalog: list[CatalogRow], spec: dict[str, Any], used: set[int]
) -> list[CatalogRow]:
    """Every non-sticker catalog row whose weapon is listed in ``name_like``."""
    subs = [s.strip().lower() for s in spec.get("name_like", [])]
    return [
        c
        for c in catalog
        if c[0] not in used and c[3] > 0 and (not subs or _weapon_of(c[4]) in subs)
    ]


def _match_trash(
    catalog: list[CatalogRow], spec: dict[str, Any], used: set[int]
) -> list[CatalogRow]:
    """The cheapest ``count`` real-priced filler skins, optionally restricted to
    ``name_like`` weapons (e.g. cheap shotguns)."""
    subs = [s.strip().lower() for s in spec.get("name_like", [])]
    rows = [
        c
        for c in catalog
        if c[0] not in used and c[3] > 0 and c[5] and (not subs or _weapon_of(c[4]) in subs)
    ]
    rows.sort(key=lambda c: (c[1], c[0]))
    return rows[: spec.get("count", 3)]


def _assign_weights(
    priced: list[tuple[int, int]], case_price: int, roi: float
) -> list[dict[str, int]]:
    """Integer drop weights for a fixed item set that land the case at ``roi``.

    Weight ∝ ``price ** -alpha``; ``alpha`` is bisected so the weighted-mean
    price ≈ ``roi × case_price`` — cheap items common, pricey jackpots rare.
    ``alpha`` may go negative to lift the EV toward the priciest item; the
    target is clamped into the achievable ``(min, max)`` price band."""
    if not priced:
        return []
    prices = [max(1, p) for _, p in priced]
    pmin, pmax = min(prices), max(prices)
    target = min(max(roi * case_price, pmin * 1.0001), pmax * 0.9999)

    def ev(alpha: float) -> float:
        ws = [pr ** (-alpha) for pr in prices]
        return sum(pr * w for pr, w in zip(prices, ws)) / sum(ws)

    lo, hi = -10.0, 10.0  # ev(lo) → pmax (favour pricey); ev(hi) → pmin (favour cheap)
    for _ in range(100):
        mid = (lo + hi) / 2
        if ev(mid) > target:
            lo = mid
        else:
            hi = mid
    raw = [pr ** (-(lo + hi) / 2) for pr in prices]
    total = sum(raw)
    return [
        {"catalog_id": cid, "weight": max(1, round(w / total * 1_000_000))}
        for (cid, _), w in zip(priced, raw)
    ]


def build_predefined_items(
    catalog: list[CatalogRow], design: dict[str, Any]
) -> list[dict[str, int]]:
    """Drop table for a hand-picked case: resolve ``names`` + ``pool`` + ``trash``
    to catalog rows (no reuse), then solve per-item weights for ``roi``."""
    used: set[int] = set()
    picked: list[tuple[int, int]] = []

    def take(row: CatalogRow) -> None:
        used.add(row[0])
        picked.append((row[0], row[1]))

    for name in design.get("names", []):
        row = _match_name(catalog, name, used)
        if row is None:
            log.warning("seed: case %s — no catalog match for %r", design["key"], name)
            continue
        take(row)
    if "pool" in design:
        for row in _match_pool(catalog, design["pool"], used):
            take(row)
    if "trash" in design:
        for row in _match_trash(catalog, design["trash"], used):
            take(row)
    return _assign_weights(picked, design["price"], design["roi"])


async def seed_cases(db: AsyncSession) -> None:
    """(Re)build every designed case from the current catalog. Commits."""
    rows = (
        await db.execute(
            select(
                SkinCatalog.id,
                SkinCatalog.price,
                SkinCatalog.tier,
                SkinCatalog.weapon_defindex,
                SkinCatalog.display_name,
                SkinCatalog.wear_prices,
            )
        )
    ).all()
    # has_real_price: a market-priced skin (non-empty wear_prices) vs a
    # rarity-median fallback — only real ones are eligible as trash filler.
    catalog: list[CatalogRow] = [
        (
            int(r.id),
            int(r.price),
            int(r.tier),
            int(r.weapon_defindex),
            r.display_name,
            bool(r.wear_prices),
        )
        for r in rows
    ]
    if not catalog:
        raise RuntimeError("skin_catalog is empty — seed the catalog first")

    for design in CASE_DESIGNS:
        ins = (
            pg_insert(SkinCase)
            .values(
                key=design["key"],
                name=design["name"],
                price=design["price"],
                image_url=f"/cases/{design['key']}.png",
            )
            .on_conflict_do_update(
                constraint="uq_skin_case_key",
                set_={
                    "name": design["name"],
                    "price": design["price"],
                    "image_url": f"/cases/{design['key']}.png",
                },
            )
            .returning(SkinCase.id)
        )
        case_id = (await db.execute(ins)).scalar_one()
        await db.execute(delete(SkinCaseItem).where(SkinCaseItem.case_id == case_id))

        items = (
            build_case_items(catalog, design)
            if "buckets" in design
            else build_predefined_items(catalog, design)
        )
        for it in items:
            it["case_id"] = case_id
        if items:
            await db.execute(pg_insert(SkinCaseItem).values(items))
        log.info("seed: case %s → %d items", design["key"], len(items))

    await db.commit()


async def _run_catalog() -> None:
    log.info("seed: fetching live skin + price dataset…")
    rows = await fetch_catalog_rows()
    async with async_session_maker() as db:
        n = await seed_catalog(db, rows)
        total = (await db.execute(select(func.count()).select_from(SkinCatalog))).scalar_one()
    log.info("seed: upserted %d catalog rows (%d total)", n, total)


async def _run_cases() -> None:
    async with async_session_maker() as db:
        await seed_cases(db)
    log.info("seed: cases rebuilt")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    asyncio.run(_run_cases() if "--cases" in sys.argv else _run_catalog())


if __name__ == "__main__":
    main()
