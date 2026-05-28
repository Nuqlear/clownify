"""Catalog upsert idempotency, skin grants, equip/replace, and inventory
against real Postgres.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db import async_session_maker
from app.models.player import Player
from app.models.player_loadout import PlayerLoadout
from app.models.player_skin import PlayerSkin
from app.models.skin_catalog import SkinCatalog
from app.services.balance_service import get_balance
from app.services.skins_service import (
    InvalidSwapError,
    SkinNotOwnedError,
    equip_skin,
    grant_skin,
    list_inventory,
    sell_skin,
    sell_skins,
    swap_skin,
)
from app.settings import get_settings

pytestmark = pytest.mark.asyncio

_BASE = 76561198_900_000_000
PA, PB = _BASE + 1, _BASE + 2

# Two AK paint kits (same weapon_defindex=7) + one Glock (defindex=4).
AK_REDLINE = dict(weapon_defindex=7, weapon_name="AK-47", paint_kit_id=282)
AK_ASIIMOV = dict(weapon_defindex=7, weapon_name="AK-47", paint_kit_id=279)
GLOCK_FADE = dict(weapon_defindex=4, weapon_name="Glock-18", paint_kit_id=38)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _make_players() -> None:
    async with async_session_maker() as db:
        db.add_all([Player(steam_id=PA, is_friend=True), Player(steam_id=PB, is_friend=True)])
        await db.commit()


async def _catalog(
    spec: dict,
    *,
    tier: int = 6,
    price: int = 100,
    wear_prices: dict | None = None,
    min_float: float = 0.0,
    max_float: float = 1.0,
) -> int:
    async with async_session_maker() as db:
        row = SkinCatalog(
            display_name=f"{spec['weapon_name']} | test {spec['paint_kit_id']}",
            rarity="Covert",
            tier=tier,
            price=price,
            wear_prices=wear_prices or {},
            min_float=min_float,
            max_float=max_float,
            **spec,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return row.id


async def test_catalog_upsert_is_idempotent(clean_db: None) -> None:
    # Simulate the seed running twice with a changed tier: one row, updated.
    def _values(tier: int) -> dict:
        return {
            **AK_REDLINE,
            "display_name": "AK-47 | Redline",
            "rarity": "Classified",
            "tier": tier,
            "price": 42,
            "wear_prices": {"FT": 42},
            "min_float": 0.1,
            "max_float": 0.7,
        }

    async with async_session_maker() as db:
        for tier in (5, 6):  # second run bumps tier
            stmt = pg_insert(SkinCatalog).values(_values(tier))
            stmt = stmt.on_conflict_do_update(
                constraint="uq_skin_catalog_weapon_paintkit",
                set_={"tier": stmt.excluded.tier},
            )
            await db.execute(stmt)
            await db.commit()

        count = (await db.execute(select(func.count()).select_from(SkinCatalog))).scalar_one()
        row = (
            await db.execute(
                select(SkinCatalog).where(
                    SkinCatalog.weapon_defindex == 7, SkinCatalog.paint_kit_id == 282
                )
            )
        ).scalar_one()
    assert count == 1
    assert row.tier == 6


async def test_grant_creates_instance_with_rolled_wear(clean_db: None) -> None:
    await _make_players()
    cid = await _catalog(AK_REDLINE, min_float=0.1, max_float=0.5)
    async with async_session_maker() as db:
        skin = await grant_skin(db, steam_id=PA, catalog_id=cid, acquired_via="grant")
        await db.commit()
        assert skin.id is not None
        assert 0.1 <= skin.wear <= 0.5
        assert 0 <= skin.seed <= 1000
        assert skin.acquired_via == "grant"


async def test_equip_replaces_per_weapon(clean_db: None) -> None:
    await _make_players()
    redline = await _catalog(AK_REDLINE)
    asiimov = await _catalog(AK_ASIIMOV)
    async with async_session_maker() as db:
        s1 = await grant_skin(db, steam_id=PA, catalog_id=redline, acquired_via="grant")
        s2 = await grant_skin(db, steam_id=PA, catalog_id=asiimov, acquired_via="grant")
        await db.commit()
        s1_id, s2_id = s1.id, s2.id

    async with async_session_maker() as db:
        await equip_skin(db, steam_id=PA, player_skin_id=s1_id)
    async with async_session_maker() as db:
        await equip_skin(db, steam_id=PA, player_skin_id=s2_id)

    async with async_session_maker() as db:
        rows = (
            (
                await db.execute(
                    select(PlayerLoadout).where(
                        PlayerLoadout.player_steam_id == PA, PlayerLoadout.weapon_defindex == 7
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(rows) == 1  # one equipped skin per weapon
    assert rows[0].player_skin_id == s2_id


async def test_cannot_equip_unowned_skin(clean_db: None) -> None:
    await _make_players()
    cid = await _catalog(GLOCK_FADE)
    async with async_session_maker() as db:
        skin = await grant_skin(db, steam_id=PA, catalog_id=cid, acquired_via="grant")
        await db.commit()
        skin_id = skin.id

    async with async_session_maker() as db:
        with pytest.raises(SkinNotOwnedError):
            await equip_skin(db, steam_id=PB, player_skin_id=skin_id)


async def test_inventory_excludes_consumed_and_flags_equipped(clean_db: None) -> None:
    await _make_players()
    redline = await _catalog(AK_REDLINE)
    glock = await _catalog(GLOCK_FADE)
    async with async_session_maker() as db:
        s1 = await grant_skin(db, steam_id=PA, catalog_id=redline, acquired_via="grant")
        s2 = await grant_skin(db, steam_id=PA, catalog_id=glock, acquired_via="case")
        # Consume a third skin → must not appear in inventory.
        s3 = await grant_skin(db, steam_id=PA, catalog_id=redline, acquired_via="upgrade")
        s3.consumed_at = _now()
        await db.commit()
        s1_id = s1.id

    async with async_session_maker() as db:
        await equip_skin(db, steam_id=PA, player_skin_id=s1_id)

    async with async_session_maker() as db:
        inv = await list_inventory(db, steam_id=PA)

    by_id = {skin.id: (cat, equipped) for skin, cat, equipped in inv}
    assert len(inv) == 2  # consumed one excluded
    assert by_id[s1_id][1] is True  # equipped
    assert by_id[s2.id][1] is False


async def test_sell_credits_full_price_and_consumes(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECONOMY_STARTER_BALANCE", "0")
    get_settings.cache_clear()  # default sell ratio 1.0
    await _make_players()
    cid = await _catalog(AK_REDLINE)  # price 100, wear_prices {} → instance price 100
    async with async_session_maker() as db:
        skin = await grant_skin(db, steam_id=PA, catalog_id=cid, acquired_via="grant")
        await db.commit()
        skin_id, price = skin.id, skin.price

    async with async_session_maker() as db:
        credited, balance = await sell_skin(db, steam_id=PA, player_skin_id=skin_id)
    assert credited == price  # full price (ratio 1.0)
    assert balance == price

    async with async_session_maker() as db:
        row = await db.get(PlayerSkin, skin_id)
        assert row is not None and row.consumed_at is not None
        assert await get_balance(db, steam_id=PA) == price
        await db.commit()
        # selling again is rejected (already consumed)
        with pytest.raises(SkinNotOwnedError):
            await sell_skin(db, steam_id=PA, player_skin_id=skin_id)


async def test_sell_skins_bulk_sells_owned_and_skips_others(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECONOMY_STARTER_BALANCE", "0")
    get_settings.cache_clear()  # default sell ratio 1.0
    await _make_players()
    cid = await _catalog(AK_REDLINE)  # price 100
    async with async_session_maker() as db:
        a = await grant_skin(db, steam_id=PA, catalog_id=cid, acquired_via="grant")
        b = await grant_skin(db, steam_id=PA, catalog_id=cid, acquired_via="grant")
        other = await grant_skin(db, steam_id=PB, catalog_id=cid, acquired_via="grant")
        await db.commit()
        a_id, b_id, other_id = a.id, b.id, other.id

    # PA sells both of theirs; PB's id + a bogus id are silently skipped.
    async with async_session_maker() as db:
        sold, credited, balance = await sell_skins(
            db, steam_id=PA, player_skin_ids=[a_id, b_id, other_id, 999_999]
        )
    assert sold == 2
    assert credited == 200  # 2 × 100, full price
    assert balance == 200

    async with async_session_maker() as db:
        skin_a = await db.get(PlayerSkin, a_id)
        skin_b = await db.get(PlayerSkin, b_id)
        skin_other = await db.get(PlayerSkin, other_id)
        assert skin_a is not None and skin_b is not None and skin_other is not None
        assert skin_a.consumed_at is not None
        assert skin_b.consumed_at is not None
        assert skin_other.consumed_at is None  # PB's untouched
        # selling the now-consumed ids again is a no-op (no double credit)
        sold2, credited2, _ = await sell_skins(db, steam_id=PA, player_skin_ids=[a_id, b_id])
    assert sold2 == 0 and credited2 == 0


async def test_swap_grants_cheaper_skin_and_refunds_diff(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECONOMY_STARTER_BALANCE", "0")
    get_settings.cache_clear()
    await _make_players()
    stake_cid = await _catalog(AK_REDLINE, price=100)  # instance price 100
    target_cid = await _catalog(AK_ASIIMOV, price=40)
    async with async_session_maker() as db:
        stake = await grant_skin(db, steam_id=PA, catalog_id=stake_cid, acquired_via="grant")
        await db.commit()
        stake_id, stake_price = stake.id, stake.price

    async with async_session_maker() as db:
        result = await swap_skin(
            db, steam_id=PA, stake_player_skin_id=stake_id, target_catalog_id=target_cid
        )
    assert result.credited == stake_price - 40
    assert result.balance == stake_price - 40
    assert result.granted_skin.acquired_via == "swap"
    assert result.granted_catalog.id == target_cid

    async with async_session_maker() as db:
        old = await db.get(PlayerSkin, stake_id)
        assert old is not None and old.consumed_at is not None  # staked skin consumed
        assert await get_balance(db, steam_id=PA) == stake_price - 40
        await db.commit()
        # swapping the now-consumed skin again is rejected
        with pytest.raises(SkinNotOwnedError):
            await swap_skin(
                db, steam_id=PA, stake_player_skin_id=stake_id, target_catalog_id=target_cid
            )


async def test_swap_rejects_target_not_cheaper(clean_db: None) -> None:
    await _make_players()
    stake_cid = await _catalog(AK_REDLINE, price=100)
    target_cid = await _catalog(AK_ASIIMOV, price=100)  # equal price → not cheaper
    async with async_session_maker() as db:
        stake = await grant_skin(db, steam_id=PA, catalog_id=stake_cid, acquired_via="grant")
        await db.commit()
        stake_id = stake.id

    async with async_session_maker() as db:
        with pytest.raises(InvalidSwapError):
            await swap_skin(
                db, steam_id=PA, stake_player_skin_id=stake_id, target_catalog_id=target_cid
            )


async def test_swap_wear_bucket_drives_refund(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECONOMY_STARTER_BALANCE", "0")
    get_settings.cache_clear()
    await _make_players()
    stake_cid = await _catalog(AK_REDLINE, price=100)
    # Target priced per condition: picking BS (cheapest) refunds the most.
    target_cid = await _catalog(
        AK_ASIIMOV, price=50, wear_prices={"FT": 50, "BS": 20}, min_float=0.0, max_float=1.0
    )
    async with async_session_maker() as db:
        stake = await grant_skin(db, steam_id=PA, catalog_id=stake_cid, acquired_via="grant")
        await db.commit()
        stake_id = stake.id

    async with async_session_maker() as db:
        result = await swap_skin(
            db,
            steam_id=PA,
            stake_player_skin_id=stake_id,
            target_catalog_id=target_cid,
            target_wear="BS",
        )
    assert result.credited == 100 - 20  # refund off the BS bucket price
    assert 0.45 <= result.granted_skin.wear <= 1.0  # rolled into the BS band
