"""DB orchestration for the skin catalog, inventory, and equipped loadout.

Pure tiering / RNG live in ``app.skins``; this layer touches the DB:

* ``grant_skin`` — mints one owned ``player_skin`` instance with a rolled
  wear (within the catalog entry's float range) and pattern seed. Shared by
  case opens, upgrades, and starter/admin grants. Does NOT commit (composes
  inside a gambling transaction); ``flush`` populates the new id.
* ``equip_skin`` / ``unequip_weapon`` — manage the per-weapon loadout.
* ``list_catalog`` / ``list_inventory`` / ``loadout_for_players`` — reads.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.player_loadout import PlayerLoadout
from app.models.player_skin import PlayerSkin
from app.models.skin_catalog import SkinCatalog
from app.services.balance_service import credit, get_balance
from app.skins.pricing import bucket_bounds, instance_price
from app.skins.rng import new_server_seed, roll_float, roll_pattern_seed, roll_wear
from app.settings import get_settings


class SkinError(Exception):
    """Base for skin-ownership / catalog failures (mapped to 4xx)."""


class CatalogEntryNotFoundError(SkinError):
    """The referenced catalog entry doesn't exist."""


class SkinNotOwnedError(SkinError):
    """The player doesn't own that skin instance (or it's been consumed)."""


class SkinNotEquippableError(SkinError):
    """The item isn't a weapon skin (e.g. a sticker) and can't be equipped."""


class InvalidSwapError(SkinError):
    """The swap target isn't cheaper than the skin being swapped away."""


@dataclass
class SwapResult:
    granted_skin: PlayerSkin
    granted_catalog: SkinCatalog
    credited: int
    balance: int


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def grant_skin(
    db: AsyncSession,
    *,
    steam_id: int,
    catalog_id: int,
    acquired_via: str,
    server_seed: str | None = None,
    nonce: int = 0,
    stattrak: bool = False,
    wear_bucket: str | None = None,
    now: datetime | None = None,
) -> PlayerSkin:
    """Mint one owned skin instance with rolled wear + pattern seed.

    Wear is rolled within the catalog entry's ``[min_float, max_float]`` using
    ``roll_float(server_seed, nonce)``; the pattern seed uses ``nonce + 1``. A
    caller doing gambling passes its own ``server_seed``/``nonce`` so the grant
    is part of the same auditable draw; ad-hoc grants get a fresh seed. When
    ``wear_bucket`` is set (the upgrade float picker), the wear is rolled within
    that condition's range intersected with the paint's float range — so the
    granted instance matches the condition the player paid odds for. Does not
    commit; flushes so ``.id`` is populated.
    """
    cat = await db.get(SkinCatalog, catalog_id)
    if cat is None:
        raise CatalogEntryNotFoundError(f"no skin_catalog id={catalog_id}")
    server_seed = server_seed or new_server_seed()
    lo, hi = cat.min_float, cat.max_float
    if wear_bucket is not None:
        b_lo, b_hi = bucket_bounds(wear_bucket)
        lo, hi = max(lo, b_lo), min(hi, b_hi)
        if lo > hi:  # the condition doesn't overlap this paint's float range
            lo, hi = cat.min_float, cat.max_float
    wear = roll_wear(lo, hi, roll_float(server_seed, nonce))
    seed = roll_pattern_seed(roll_float(server_seed, nonce + 1))
    price = instance_price(cat.wear_prices, wear, cat.price)
    skin = PlayerSkin(
        player_steam_id=steam_id,
        catalog_id=catalog_id,
        wear=wear,
        seed=seed,
        price=price,
        stattrak=stattrak,
        acquired_via=acquired_via,
        acquired_at=now or _now(),
    )
    db.add(skin)
    await db.flush()
    return skin


async def equip_skin(db: AsyncSession, *, steam_id: int, player_skin_id: int) -> int:
    """Equip an owned skin for its weapon. Returns the weapon defindex.

    Raises ``SkinNotOwnedError`` if the instance isn't the caller's (or is
    consumed). Replaces any skin previously equipped for that weapon. Commits.
    """
    skin = await db.get(PlayerSkin, player_skin_id)
    if skin is None or skin.player_steam_id != steam_id or skin.consumed_at is not None:
        raise SkinNotOwnedError(f"player {steam_id} does not own skin {player_skin_id}")
    cat = await db.get(SkinCatalog, skin.catalog_id)
    if cat is None:  # pragma: no cover - FK guarantees it
        raise CatalogEntryNotFoundError(f"no skin_catalog id={skin.catalog_id}")
    if cat.weapon_defindex == 0:
        raise SkinNotEquippableError("stickers can't be equipped")
    now = _now()
    await db.execute(
        pg_insert(PlayerLoadout)
        .values(
            player_steam_id=steam_id,
            weapon_defindex=cat.weapon_defindex,
            player_skin_id=player_skin_id,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[PlayerLoadout.player_steam_id, PlayerLoadout.weapon_defindex],
            set_={"player_skin_id": player_skin_id, "updated_at": now},
        )
    )
    await db.commit()
    return cat.weapon_defindex


async def unequip_weapon(db: AsyncSession, *, steam_id: int, weapon_defindex: int) -> None:
    """Clear the equipped skin for a weapon (falls back to default). Commits."""
    row = await db.get(PlayerLoadout, (steam_id, weapon_defindex))
    if row is not None:
        await db.delete(row)
        await db.commit()


async def sell_skin(db: AsyncSession, *, steam_id: int, player_skin_id: int) -> tuple[int, int]:
    """Sell an owned skin back for currency. Returns ``(credited, balance)``.

    Credits ``price × SKINS_SELL_RATIO`` (full price by default), consumes the
    instance, and clears it from any loadout slot. Raises ``SkinNotOwnedError``
    if it isn't the caller's (or already consumed). Commits.
    """
    skin = await db.get(PlayerSkin, player_skin_id)
    if skin is None or skin.player_steam_id != steam_id or skin.consumed_at is not None:
        raise SkinNotOwnedError(f"player {steam_id} does not own skin {player_skin_id}")
    now = _now()
    amount = max(1, round(skin.price * get_settings().skins_sell_ratio))
    skin.consumed_at = now
    await db.execute(delete(PlayerLoadout).where(PlayerLoadout.player_skin_id == player_skin_id))
    await credit(
        db,
        steam_id=steam_id,
        amount=amount,
        reason="sell",
        ref_type="player_skin",
        ref_id=player_skin_id,
        idempotency_key=f"sell:{player_skin_id}",
        now=now,
    )
    balance = await get_balance(db, steam_id=steam_id)
    await db.commit()
    return amount, balance


async def sell_skins(
    db: AsyncSession, *, steam_id: int, player_skin_ids: list[int]
) -> tuple[int, int, int]:
    """Sell many owned skins at once (inventory 'sell all'). Returns
    ``(sold_count, total_credited, balance)``.

    Silently skips ids the caller doesn't own and already-consumed ones, so a
    stale client list can't error or sell someone else's skins. Credits
    ``price × SKINS_SELL_RATIO`` per skin, consumes each, clears loadout slots,
    and commits once."""
    if player_skin_ids:
        ratio = get_settings().skins_sell_ratio
        now = _now()
        rows = list(
            (
                await db.execute(
                    select(PlayerSkin).where(
                        PlayerSkin.id.in_(player_skin_ids),
                        PlayerSkin.player_steam_id == steam_id,
                        PlayerSkin.consumed_at.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
    else:
        rows = []

    sold = 0
    credited = 0
    for skin in rows:
        amount = max(1, round(skin.price * ratio))
        skin.consumed_at = now
        applied = await credit(
            db,
            steam_id=steam_id,
            amount=amount,
            reason="sell",
            ref_type="player_skin",
            ref_id=skin.id,
            idempotency_key=f"sell:{skin.id}",
            now=now,
        )
        if applied:
            sold += 1
            credited += amount
    if rows:
        await db.execute(
            delete(PlayerLoadout).where(PlayerLoadout.player_skin_id.in_([s.id for s in rows]))
        )
    balance = await get_balance(db, steam_id=steam_id)
    await db.commit()
    return sold, credited, balance


async def swap_skin(
    db: AsyncSession,
    *,
    steam_id: int,
    stake_player_skin_id: int,
    target_catalog_id: int,
    target_wear: str | None = None,
) -> SwapResult:
    """Swap an owned skin for a cheaper catalog skin, refunding the difference.

    Deterministic — no gamble: the staked skin is consumed, the target is
    granted (wear rolled into ``target_wear`` if given, else the reference
    price + a free roll), and ``stake.price - target_price`` is credited to
    the player's balance. The whole exchange is value-neutral.

    Raises ``SkinNotOwnedError`` (stake not owned / already consumed),
    ``CatalogEntryNotFoundError`` (bad target), or ``InvalidSwapError`` (target
    not cheaper than the stake). Commits.
    """
    stake = await db.get(PlayerSkin, stake_player_skin_id)
    if stake is None or stake.player_steam_id != steam_id or stake.consumed_at is not None:
        raise SkinNotOwnedError(f"player {steam_id} does not own skin {stake_player_skin_id}")
    target = await db.get(SkinCatalog, target_catalog_id)
    if target is None:
        raise CatalogEntryNotFoundError(f"no skin_catalog id={target_catalog_id}")
    if target_wear and target.wear_prices and target_wear in target.wear_prices:
        target_price, wear_bucket = int(target.wear_prices[target_wear]), target_wear
    else:
        target_price, wear_bucket = target.price, None
    if target_price >= stake.price:
        raise InvalidSwapError("swap target must be cheaper than the skin you swap away")

    now = _now()
    stake.consumed_at = now
    await db.execute(
        delete(PlayerLoadout).where(PlayerLoadout.player_skin_id == stake_player_skin_id)
    )
    granted = await grant_skin(
        db,
        steam_id=steam_id,
        catalog_id=target_catalog_id,
        acquired_via="swap",
        wear_bucket=wear_bucket,
        now=now,
    )
    credited = stake.price - target_price
    if credited > 0:
        await credit(
            db,
            steam_id=steam_id,
            amount=credited,
            reason="swap",
            ref_type="player_skin",
            ref_id=stake_player_skin_id,
            idempotency_key=f"swap:{stake_player_skin_id}",
            now=now,
        )
    balance = await get_balance(db, steam_id=steam_id)
    await db.commit()
    return SwapResult(
        granted_skin=granted, granted_catalog=target, credited=credited, balance=balance
    )


async def list_catalog(
    db: AsyncSession,
    *,
    weapon_defindex: int | None = None,
    tier: int | None = None,
    q: str | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    order: str = "price_asc",
    exclude_stickers: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> list[SkinCatalog]:
    """Catalog entries, optionally filtered by weapon, tier, name, and price
    range. ``order`` is ``price_asc`` (cheapest-first, the default — so the
    upgrade target picker returns the items closest above the stake) or
    ``price_desc`` (priciest-first — the swap picker wants the items closest
    below the stake). ``exclude_stickers`` drops the non-weapon items
    (``weapon_defindex == 0``) — the swap target picker only wants equippable
    skins."""
    stmt = select(SkinCatalog)
    if weapon_defindex is not None:
        stmt = stmt.where(SkinCatalog.weapon_defindex == weapon_defindex)
    if exclude_stickers:
        stmt = stmt.where(SkinCatalog.weapon_defindex != 0)
    if tier is not None:
        stmt = stmt.where(SkinCatalog.tier == tier)
    if q:
        stmt = stmt.where(SkinCatalog.display_name.ilike(f"%{q}%"))
    if min_price is not None:
        stmt = stmt.where(SkinCatalog.price >= min_price)
    if max_price is not None:
        stmt = stmt.where(SkinCatalog.price <= max_price)
    price_col = SkinCatalog.price.desc() if order == "price_desc" else SkinCatalog.price.asc()
    stmt = stmt.order_by(price_col, SkinCatalog.display_name).limit(limit).offset(offset)
    return list((await db.execute(stmt)).scalars().all())


async def list_inventory(
    db: AsyncSession, *, steam_id: int
) -> list[tuple[PlayerSkin, SkinCatalog, bool]]:
    """A player's owned (non-consumed) skins with catalog + equipped flag."""
    equipped_ids = set(
        (
            await db.execute(
                select(PlayerLoadout.player_skin_id).where(
                    PlayerLoadout.player_steam_id == steam_id
                )
            )
        )
        .scalars()
        .all()
    )
    rows = (
        await db.execute(
            select(PlayerSkin, SkinCatalog)
            .join(SkinCatalog, PlayerSkin.catalog_id == SkinCatalog.id)
            .where(
                PlayerSkin.player_steam_id == steam_id,
                PlayerSkin.consumed_at.is_(None),
            )
            .order_by(SkinCatalog.tier.desc(), PlayerSkin.acquired_at.desc())
        )
    ).all()
    return [(skin, cat, skin.id in equipped_ids) for skin, cat in rows]


async def loadout_for_players(
    db: AsyncSession, *, steam_ids: list[int]
) -> dict[int, list[tuple[SkinCatalog, PlayerSkin]]]:
    """Equipped (catalog, instance) pairs per player — the in-match loadout.

    Only weapons with an equipped skin appear; unequipped weapons are omitted
    so the player keeps the default. Used by the signed loadout endpoint.
    """
    if not steam_ids:
        return {}
    rows = (
        await db.execute(
            select(PlayerLoadout.player_steam_id, SkinCatalog, PlayerSkin)
            .join(PlayerSkin, PlayerLoadout.player_skin_id == PlayerSkin.id)
            .join(SkinCatalog, PlayerSkin.catalog_id == SkinCatalog.id)
            .where(
                PlayerLoadout.player_steam_id.in_(steam_ids),
                PlayerSkin.consumed_at.is_(None),
                SkinCatalog.weapon_defindex != 0,
            )
        )
    ).all()
    out: dict[int, list[tuple[SkinCatalog, PlayerSkin]]] = {sid: [] for sid in steam_ids}
    for steam_id, cat, skin in rows:
        out.setdefault(int(steam_id), []).append((cat, skin))
    return out


__all__ = [
    "CatalogEntryNotFoundError",
    "InvalidSwapError",
    "SkinError",
    "SkinNotEquippableError",
    "SkinNotOwnedError",
    "SwapResult",
    "equip_skin",
    "grant_skin",
    "list_catalog",
    "list_inventory",
    "loadout_for_players",
    "sell_skin",
    "sell_skins",
    "swap_skin",
    "unequip_weapon",
]
