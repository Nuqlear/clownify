"""Gambling against real Postgres: weighted case draws, atomic debit +
insufficient-funds rollback, event-keyed charge-once, and upgrade
success/failure/eligibility.

The draw RNG is made deterministic by monkeypatching
``gambling_service.roll_float`` (the pick / success roll); wear/seed rolls go
through ``skins_service``'s own ``roll_float`` and stay random.
"""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

import app.services.gambling_service as gs
from app.db import async_session_maker
from app.models.balance_ledger import BalanceLedger
from app.models.case_open import CaseOpen
from app.models.player import Player
from app.models.player_skin import PlayerSkin
from app.models.skin_case import SkinCase, SkinCaseItem
from app.models.skin_catalog import SkinCatalog
from app.services.balance_service import InsufficientFundsError, credit, get_balance
from app.services.gambling_service import (
    InvalidUpgradeError,
    SkinNotOwnedError,
    open_case,
    upgrade_skin,
)
from app.services.skins_service import grant_skin
from app.settings import get_settings

pytestmark = pytest.mark.asyncio

_BASE = 76561198_950_000_000
PA, PB = _BASE + 1, _BASE + 2


def _prep_env(monkeypatch: pytest.MonkeyPatch, **overrides: str) -> None:
    monkeypatch.setenv("ECONOMY_STARTER_BALANCE", "0")
    for k, v in overrides.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()


async def _players() -> None:
    async with async_session_maker() as db:
        db.add_all([Player(steam_id=PA, is_friend=True), Player(steam_id=PB, is_friend=True)])
        await db.commit()


async def _cat(defindex: int, paint: int, tier: int, price: int = 100) -> int:
    async with async_session_maker() as db:
        row = SkinCatalog(
            weapon_defindex=defindex,
            weapon_name=f"W{defindex}",
            paint_kit_id=paint,
            display_name=f"W{defindex} | p{paint}",
            rarity="test",
            tier=tier,
            price=price,
            wear_prices={},
            min_float=0.0,
            max_float=1.0,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return row.id


async def _case(key: str, price: int, items: list[tuple[int, int]]) -> int:
    async with async_session_maker() as db:
        case = SkinCase(key=key, name=key.title(), price=price)
        db.add(case)
        await db.commit()
        await db.refresh(case)
        db.add_all([SkinCaseItem(case_id=case.id, catalog_id=cid, weight=w) for cid, w in items])
        await db.commit()
        return case.id


async def _give(steam_id: int, amount: int) -> None:
    async with async_session_maker() as db:
        await credit(
            db,
            steam_id=steam_id,
            amount=amount,
            reason="win",
            idempotency_key=f"seed:{steam_id}:{amount}",
        )
        await db.commit()


# --------------------------------------------------------------------------
# Cases
# --------------------------------------------------------------------------


async def test_open_case_debits_and_grants_from_drop_table(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)
    await _players()
    cid = await _cat(7, 100, tier=3)
    await _case("c1", 100, [(cid, 1)])
    await _give(PA, 100)
    monkeypatch.setattr(gs, "roll_float", lambda seed, nonce: 0.0)

    async with async_session_maker() as db:
        result = await open_case(db, steam_id=PA, case_key="c1")

    assert result.catalog.id == cid
    assert result.cost == 100
    assert result.balance == 0
    async with async_session_maker() as db:
        skins = (
            (await db.execute(select(PlayerSkin).where(PlayerSkin.player_steam_id == PA)))
            .scalars()
            .all()
        )
        opens = (
            (await db.execute(select(CaseOpen).where(CaseOpen.player_steam_id == PA)))
            .scalars()
            .all()
        )
    assert len(skins) == 1 and skins[0].acquired_via == "case"
    assert len(opens) == 1 and opens[0].granted_player_skin_id == skins[0].id


async def test_open_case_respects_weights(clean_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _prep_env(monkeypatch)
    await _players()
    low = await _cat(7, 1, tier=3)
    high = await _cat(7, 2, tier=3)
    await _case("c2", 0, [(low, 1), (high, 9)])  # total weight 10
    # r=0.05 → threshold 0.5 < 1 → low; r=0.5 → 5.0 ≥ 1, < 10 → high.
    monkeypatch.setattr(gs, "roll_float", lambda seed, nonce: 0.05)
    async with async_session_maker() as db:
        r1 = await open_case(db, steam_id=PA, case_key="c2")
    monkeypatch.setattr(gs, "roll_float", lambda seed, nonce: 0.5)
    async with async_session_maker() as db:
        r2 = await open_case(db, steam_id=PA, case_key="c2")
    assert r1.catalog.id == low
    assert r2.catalog.id == high


async def test_open_case_insufficient_funds_rolls_back(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)
    await _players()
    cid = await _cat(7, 100, tier=3)
    await _case("c3", 100, [(cid, 1)])
    await _give(PA, 50)
    monkeypatch.setattr(gs, "roll_float", lambda seed, nonce: 0.0)

    async with async_session_maker() as db:
        with pytest.raises(InsufficientFundsError):
            await open_case(db, steam_id=PA, case_key="c3")
        await db.rollback()

    async with async_session_maker() as db:
        bal = await get_balance(db, steam_id=PA)
        await db.commit()
        skins = (await db.execute(select(func.count()).select_from(PlayerSkin))).scalar_one()
        opens = (await db.execute(select(func.count()).select_from(CaseOpen))).scalar_one()
    assert bal == 50  # untouched
    assert skins == 0  # nothing granted
    assert opens == 0  # audit row rolled back too


async def test_open_case_charges_once_per_event(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)
    await _players()
    cid = await _cat(7, 100, tier=3)
    await _case("c4", 100, [(cid, 1)])
    await _give(PA, 100)
    monkeypatch.setattr(gs, "roll_float", lambda seed, nonce: 0.0)
    async with async_session_maker() as db:
        await open_case(db, steam_id=PA, case_key="c4")
    async with async_session_maker() as db:
        debits = (
            await db.execute(
                select(func.count())
                .select_from(BalanceLedger)
                .where(BalanceLedger.player_steam_id == PA, BalanceLedger.reason == "case_open")
            )
        ).scalar_one()
    assert debits == 1


# --------------------------------------------------------------------------
# Upgrades
# --------------------------------------------------------------------------


async def test_upgrade_success_replaces_stake(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)
    await _players()
    stake_cat = await _cat(7, 10, tier=6, price=100)
    target_cat = await _cat(7, 11, tier=7, price=1000)
    await _give(PA, 1000)
    async with async_session_maker() as db:
        stake = await grant_skin(db, steam_id=PA, catalog_id=stake_cat, acquired_via="grant")
        await db.commit()
        stake_id = stake.id
    monkeypatch.setattr(gs, "roll_float", lambda seed, nonce: 0.0)  # always succeeds

    async with async_session_maker() as db:
        result = await upgrade_skin(
            db, steam_id=PA, stake_player_skin_id=stake_id, target_catalog_id=target_cat
        )
    assert result.succeeded is True
    assert result.granted_catalog is not None and result.granted_catalog.id == target_cat
    async with async_session_maker() as db:
        stake_row = await db.get(PlayerSkin, stake_id)
    assert stake_row is not None and stake_row.consumed_at is not None  # stake consumed


async def test_upgrade_failure_consumes_stake(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)  # consume_on_failure defaults True
    await _players()
    stake_cat = await _cat(7, 10, tier=6, price=100)
    target_cat = await _cat(7, 11, tier=7, price=1000)
    await _give(PA, 1000)
    async with async_session_maker() as db:
        stake = await grant_skin(db, steam_id=PA, catalog_id=stake_cat, acquired_via="grant")
        await db.commit()
        stake_id = stake.id
    monkeypatch.setattr(gs, "roll_float", lambda seed, nonce: 0.999)  # always fails

    async with async_session_maker() as db:
        result = await upgrade_skin(
            db, steam_id=PA, stake_player_skin_id=stake_id, target_catalog_id=target_cat
        )
    assert result.succeeded is False
    assert result.granted_skin is None
    async with async_session_maker() as db:
        stake_row = await db.get(PlayerSkin, stake_id)
    assert stake_row is not None and stake_row.consumed_at is not None


async def test_upgrade_rejects_non_higher_price(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)
    await _players()
    stake_cat = await _cat(7, 10, tier=6, price=100)
    target_cat = await _cat(7, 11, tier=3, price=50)  # cheaper than the stake
    async with async_session_maker() as db:
        stake = await grant_skin(db, steam_id=PA, catalog_id=stake_cat, acquired_via="grant")
        await db.commit()
        stake_id = stake.id
    async with async_session_maker() as db:
        with pytest.raises(InvalidUpgradeError):
            await upgrade_skin(
                db, steam_id=PA, stake_player_skin_id=stake_id, target_catalog_id=target_cat
            )


async def test_upgrade_target_wear_prices_odds_and_rolls_in_bucket(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)  # house_edge 1.0, max_probability 0.90
    await _players()
    stake_cat = await _cat(7, 10, tier=6, price=100)  # stake worth 100
    async with async_session_maker() as db:
        target = SkinCatalog(
            weapon_defindex=7,
            weapon_name="W7",
            paint_kit_id=99,
            display_name="W7 | wear",
            rarity="test",
            tier=7,
            price=1000,  # reference (FT)
            wear_prices={"FN": 4000, "BS": 200},
            min_float=0.0,
            max_float=1.0,
        )
        db.add(target)
        await db.commit()
        await db.refresh(target)
        target_id = target.id
        stake = await grant_skin(db, steam_id=PA, catalog_id=stake_cat, acquired_via="grant")
        await db.commit()
        stake_id = stake.id
    await _give(PA, 1000)

    # A better float (FN, $40) is a far longer shot than a worse one (BS, $2);
    # an unspecified wear falls back to the reference price.
    async with async_session_maker() as db:
        _, fn_price, fn_prob = await gs.get_upgrade_odds(
            db,
            steam_id=PA,
            stake_player_skin_id=stake_id,
            target_catalog_id=target_id,
            target_wear="FN",
        )
        _, bs_price, bs_prob = await gs.get_upgrade_odds(
            db,
            steam_id=PA,
            stake_player_skin_id=stake_id,
            target_catalog_id=target_id,
            target_wear="BS",
        )
        _, ref_price, _ = await gs.get_upgrade_odds(
            db,
            steam_id=PA,
            stake_player_skin_id=stake_id,
            target_catalog_id=target_id,
        )
    assert (fn_price, bs_price, ref_price) == (4000, 200, 1000)
    assert fn_prob == pytest.approx(100 / 4000)  # 2.5%
    assert bs_prob == pytest.approx(100 / 200)  # 50%

    # Winning a BS upgrade grants an instance in the BS float range, priced at
    # the BS bucket (not the reference).
    monkeypatch.setattr(gs, "roll_float", lambda seed, nonce: 0.0)  # success
    async with async_session_maker() as db:
        result = await upgrade_skin(
            db,
            steam_id=PA,
            stake_player_skin_id=stake_id,
            target_catalog_id=target_id,
            target_wear="BS",
        )
    assert result.succeeded is True
    assert result.granted_skin is not None
    assert 0.45 <= result.granted_skin.wear <= 1.0  # BS bucket
    assert result.granted_skin.price == 200


async def test_upgrade_rejects_unowned_stake(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _prep_env(monkeypatch)
    await _players()
    stake_cat = await _cat(7, 10, tier=6, price=100)
    target_cat = await _cat(7, 11, tier=7, price=1000)
    async with async_session_maker() as db:
        stake = await grant_skin(db, steam_id=PA, catalog_id=stake_cat, acquired_via="grant")
        await db.commit()
        stake_id = stake.id
    async with async_session_maker() as db:
        with pytest.raises(SkinNotOwnedError):
            await upgrade_skin(
                db, steam_id=PB, stake_player_skin_id=stake_id, target_catalog_id=target_cat
            )
