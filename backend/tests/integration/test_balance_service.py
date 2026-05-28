"""Wallet primitives against real Postgres: starting balance, the
balance==ledger-sum invariant, idempotency, non-negativity, the guarded
atomic debit, and overspend safety under concurrency.

These hit the DB because the guarantees are Postgres-level: ``ON CONFLICT``
idempotency, the guarded ``UPDATE … WHERE balance >= :amount`` decrement,
and the row lock that serializes concurrent debits.
"""

from __future__ import annotations

import asyncio

import pytest

from app.db import async_session_maker
from app.models.player import Player
from app.services.balance_service import (
    InsufficientFundsError,
    credit,
    debit,
    get_balance,
    ledger_sum,
    load_wallet,
    set_balance,
)
from app.settings import get_settings

pytestmark = pytest.mark.asyncio

_BASE = 76561198_700_000_000
P1 = _BASE + 1


def _set_starter(monkeypatch: pytest.MonkeyPatch, value: int) -> None:
    monkeypatch.setenv("ECONOMY_STARTER_BALANCE", str(value))
    get_settings.cache_clear()


async def _make_player(steam_id: int) -> None:
    async with async_session_maker() as db:
        db.add(Player(steam_id=steam_id, is_friend=True))
        await db.commit()


async def test_starting_balance_reflects_configured_starter(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_starter(monkeypatch, 500)
    await _make_player(P1)
    async with async_session_maker() as db:
        balance = await get_balance(db, steam_id=P1)
        await db.commit()
        assert balance == 500
        # The starter grant is a ledger row, so balance == ledger sum.
        assert await ledger_sum(db, steam_id=P1) == 500


async def test_new_player_zero_when_no_starter(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_starter(monkeypatch, 0)
    await _make_player(P1)
    async with async_session_maker() as db:
        assert await get_balance(db, steam_id=P1) == 0
        await db.commit()
        assert await ledger_sum(db, steam_id=P1) == 0


async def test_credit_is_idempotent(clean_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_starter(monkeypatch, 0)
    await _make_player(P1)
    async with async_session_maker() as db:
        first = await credit(db, steam_id=P1, amount=100, reason="win", idempotency_key="k1")
        second = await credit(db, steam_id=P1, amount=100, reason="win", idempotency_key="k1")
        await db.commit()
        assert first is True
        assert second is False
        assert await get_balance(db, steam_id=P1) == 100
        assert await ledger_sum(db, steam_id=P1) == 100


async def test_balance_equals_ledger_sum_over_mixed_movements(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_starter(monkeypatch, 0)
    await _make_player(P1)
    async with async_session_maker() as db:
        await credit(db, steam_id=P1, amount=100, reason="win", idempotency_key="w")
        await credit(db, steam_id=P1, amount=50, reason="crown", idempotency_key="c")
        await debit(db, steam_id=P1, amount=30, reason="case_open", idempotency_key="o")
        await db.commit()
        assert await get_balance(db, steam_id=P1) == 120
        assert await ledger_sum(db, steam_id=P1) == 120


async def test_insufficient_funds_rejected_and_no_ledger_row(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_starter(monkeypatch, 0)
    await _make_player(P1)
    async with async_session_maker() as db:
        await credit(db, steam_id=P1, amount=50, reason="win", idempotency_key="w")
        await db.commit()
    async with async_session_maker() as db:
        with pytest.raises(InsufficientFundsError):
            await debit(db, steam_id=P1, amount=100, reason="case_open", idempotency_key="o")
        await db.rollback()
    async with async_session_maker() as db:
        # Balance untouched and the speculative debit ledger row was rolled back.
        assert await get_balance(db, steam_id=P1) == 50
        await db.commit()
        assert await ledger_sum(db, steam_id=P1) == 50


async def test_admin_set_balance_adjusts_and_keeps_invariant(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_starter(monkeypatch, 0)
    await _make_player(P1)
    async with async_session_maker() as db:
        await credit(db, steam_id=P1, amount=200, reason="win", idempotency_key="w")
        await db.commit()
    # Set down to 50 (negative adjustment), then up to 500.
    async with async_session_maker() as db:
        assert await set_balance(db, steam_id=P1, target=50) == 50
    async with async_session_maker() as db:
        assert await set_balance(db, steam_id=P1, target=500) == 500
        assert await get_balance(db, steam_id=P1) == 500
        await db.commit()
        assert await ledger_sum(db, steam_id=P1) == 500  # invariant holds


async def test_concurrent_debits_cannot_overspend(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_starter(monkeypatch, 0)
    await _make_player(P1)
    async with async_session_maker() as db:
        await credit(db, steam_id=P1, amount=100, reason="win", idempotency_key="w")
        await db.commit()

    async def _try_debit(key: str) -> bool:
        async with async_session_maker() as db:
            try:
                await debit(db, steam_id=P1, amount=100, reason="case_open", idempotency_key=key)
                await db.commit()
                return True
            except InsufficientFundsError:
                await db.rollback()
                return False

    results = await asyncio.gather(_try_debit("o1"), _try_debit("o2"))
    # Exactly one debit of 100 succeeds against a balance of 100.
    assert sum(1 for r in results if r) == 1
    async with async_session_maker() as db:
        assert await get_balance(db, steam_id=P1) == 0
        await db.commit()
        assert await ledger_sum(db, steam_id=P1) == 0


async def test_load_wallet_topups_only_filters_to_site_credits(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_starter(monkeypatch, 0)
    await _make_player(P1)
    async with async_session_maker() as db:
        await credit(db, steam_id=P1, amount=100, reason="win", idempotency_key="w")
        await credit(db, steam_id=P1, amount=50, reason="crown", idempotency_key="c")
        await credit(db, steam_id=P1, amount=20, reason="sell", idempotency_key="s")  # excluded
        await debit(db, steam_id=P1, amount=30, reason="case_open", idempotency_key="o")  # excluded
        await db.commit()

    async with async_session_maker() as db:
        full_bal, full = await load_wallet(db, steam_id=P1, limit=50)
        top_bal, tops = await load_wallet(db, steam_id=P1, limit=50, topups_only=True)

    assert full_bal == top_bal == 140  # balance is the full total either way
    assert len(full) == 4
    # Only the positive, non-sell movements remain.
    assert {e.reason for e in tops} == {"win", "crown"}
    assert all(e.amount > 0 and e.reason != "sell" for e in tops)


async def test_load_wallet_topups_only_paginates_by_keyset(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_starter(monkeypatch, 0)
    await _make_player(P1)
    async with async_session_maker() as db:
        for i in range(5):
            await credit(db, steam_id=P1, amount=10, reason="win", idempotency_key=f"w{i}")
        await credit(db, steam_id=P1, amount=99, reason="sell", idempotency_key="s")  # excluded
        await db.commit()

    async with async_session_maker() as db:
        _, page1 = await load_wallet(db, steam_id=P1, limit=2, topups_only=True)
        _, page2 = await load_wallet(
            db, steam_id=P1, limit=2, before_id=page1[-1].id, topups_only=True
        )
    # Newest-first, no overlap, sell never appears across pages.
    assert len(page1) == 2 and len(page2) == 2
    assert page1[0].id > page1[1].id > page2[0].id > page2[1].id
    assert all(e.reason == "win" for e in page1 + page2)
