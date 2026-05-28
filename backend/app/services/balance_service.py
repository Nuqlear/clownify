"""Virtual-currency wallet: balance reads + idempotent credit / debit.

The append-only ``balance_ledger`` is the source of truth; ``player_balance``
is the materialized running total, kept in lock-step inside the *same*
transaction as every ledger write so the invariant
``player_balance.balance == SUM(balance_ledger.amount)`` always holds and the
guarded debit never has to re-sum the ledger.

Idempotency (design D2 refinement): every movement carries a deterministic
``idempotency_key`` with a UNIQUE constraint. A credit/debit first tries to
``INSERT … ON CONFLICT (idempotency_key) DO NOTHING … RETURNING id``; no
returned row means "already posted" and the balance is left untouched — so
re-parses, parser retries, and accidental duplicate enqueues all no-op.
(``RETURNING`` rather than ``rowcount``: the latter reports a row even on a
suppressed conflict in this psycopg/SQLAlchemy combo.)

Overspend safety (design D8): the debit decrement is a single guarded
``UPDATE player_balance SET balance = balance - :amount
WHERE steam_id = :id AND balance >= :amount``. The row lock serializes
concurrent debits, and a zero-row result means "insufficient funds" — raised
as ``InsufficientFundsError`` so the caller rolls back (undoing the ledger
row inserted moments earlier in the same transaction).

These primitives do NOT commit — they compose inside a caller's transaction
(e.g. a case open debits, grants a skin, and writes an audit row atomically).
``load_wallet`` is the one read helper that commits, because lazily
provisioning a wallet on read is a write.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.balance_ledger import BalanceLedger
from app.models.player_balance import PlayerBalance
from app.settings import get_settings

log = logging.getLogger(__name__)


class InsufficientFundsError(Exception):
    """Raised when a debit would take a player's balance below zero."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def ensure_wallet(db: AsyncSession, *, steam_id: int, now: datetime | None = None) -> None:
    """Idempotently provision a player's wallet.

    If ``ECONOMY_STARTER_BALANCE > 0`` this posts the one-time ``starter``
    ledger row (keyed ``starter:{steam_id}``) and seeds the balance row;
    otherwise it just ensures a zero-balance row exists so the guarded debit
    has a row to lock. Safe to call on every read/write — it no-ops after the
    first time.
    """
    now = now or _now()
    starter = get_settings().economy_starter_balance
    if starter > 0:
        res = await db.execute(
            pg_insert(BalanceLedger)
            .values(
                player_steam_id=steam_id,
                amount=starter,
                reason="starter",
                ref_type="starter",
                idempotency_key=f"starter:{steam_id}",
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=[BalanceLedger.idempotency_key])
            .returning(BalanceLedger.id)
        )
        if res.scalar_one_or_none() is not None:
            await _bump_balance(db, steam_id=steam_id, delta=starter, now=now)
    else:
        await db.execute(
            pg_insert(PlayerBalance)
            .values(steam_id=steam_id, balance=0, updated_at=now)
            .on_conflict_do_nothing(index_elements=[PlayerBalance.steam_id])
        )


async def _bump_balance(db: AsyncSession, *, steam_id: int, delta: int, now: datetime) -> None:
    """Add ``delta`` (signed) to the materialized balance, inserting if absent."""
    await db.execute(
        pg_insert(PlayerBalance)
        .values(steam_id=steam_id, balance=delta, updated_at=now)
        .on_conflict_do_update(
            index_elements=[PlayerBalance.steam_id],
            set_={"balance": PlayerBalance.balance + delta, "updated_at": now},
        )
    )


async def credit(
    db: AsyncSession,
    *,
    steam_id: int,
    amount: int,
    reason: str,
    idempotency_key: str,
    match_id: int | None = None,
    ref_type: str | None = None,
    ref_id: int | None = None,
    now: datetime | None = None,
) -> bool:
    """Credit ``amount`` (> 0) to a player. Idempotent on ``idempotency_key``.

    Returns ``True`` if the credit was applied, ``False`` if it was a
    duplicate (the key already exists). Does not commit.
    """
    if amount <= 0:
        raise ValueError("credit amount must be positive")
    now = now or _now()
    await ensure_wallet(db, steam_id=steam_id, now=now)
    res = await db.execute(
        pg_insert(BalanceLedger)
        .values(
            player_steam_id=steam_id,
            amount=amount,
            reason=reason,
            match_id=match_id,
            ref_type=ref_type,
            ref_id=ref_id,
            idempotency_key=idempotency_key,
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=[BalanceLedger.idempotency_key])
        .returning(BalanceLedger.id)
    )
    if res.scalar_one_or_none() is None:
        return False
    await _bump_balance(db, steam_id=steam_id, delta=amount, now=now)
    return True


async def debit(
    db: AsyncSession,
    *,
    steam_id: int,
    amount: int,
    reason: str,
    idempotency_key: str,
    match_id: int | None = None,
    ref_type: str | None = None,
    ref_id: int | None = None,
    now: datetime | None = None,
) -> bool:
    """Debit ``amount`` (> 0) from a player. Idempotent on ``idempotency_key``.

    Returns ``True`` if charged, ``False`` if a duplicate (already charged).
    Raises ``InsufficientFundsError`` if the player can't afford it — the
    caller's rollback then undoes the ledger row written in this call. Does
    not commit.
    """
    if amount <= 0:
        raise ValueError("debit amount must be positive")
    now = now or _now()
    await ensure_wallet(db, steam_id=steam_id, now=now)
    res = await db.execute(
        pg_insert(BalanceLedger)
        .values(
            player_steam_id=steam_id,
            amount=-amount,
            reason=reason,
            match_id=match_id,
            ref_type=ref_type,
            ref_id=ref_id,
            idempotency_key=idempotency_key,
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=[BalanceLedger.idempotency_key])
        .returning(BalanceLedger.id)
    )
    if res.scalar_one_or_none() is None:
        return False
    dec = await db.execute(
        update(PlayerBalance)
        .where(PlayerBalance.steam_id == steam_id, PlayerBalance.balance >= amount)
        .values(balance=PlayerBalance.balance - amount, updated_at=now)
        .returning(PlayerBalance.steam_id)
    )
    if dec.first() is None:
        raise InsufficientFundsError(f"player {steam_id} cannot afford a debit of {amount}")
    return True


async def get_balance(db: AsyncSession, *, steam_id: int) -> int:
    """Current balance, provisioning the wallet (no commit) if first touch."""
    await ensure_wallet(db, steam_id=steam_id)
    row = await db.get(PlayerBalance, steam_id)
    return int(row.balance) if row is not None else 0


async def set_balance(
    db: AsyncSession, *, steam_id: int, target: int, actor_steam_id: int | None = None
) -> int:
    """Admin override: set a player's balance to ``target`` (>= 0).

    Records the signed difference as an ``admin`` ledger row (preserving the
    balance == SUM(ledger) invariant) and updates the materialized total.
    Commits. Returns the new balance.
    """
    if target < 0:
        raise ValueError("balance cannot be negative")
    now = _now()
    current = await get_balance(db, steam_id=steam_id)  # also provisions the wallet
    delta = target - current
    if delta != 0:
        db.add(
            BalanceLedger(
                player_steam_id=steam_id,
                amount=delta,
                reason="admin",
                ref_type="admin",
                ref_id=actor_steam_id,
                created_at=now,
            )
        )
        # The wallet row exists (ensure_wallet), so a plain UPDATE — not the
        # INSERT…ON CONFLICT bump, whose negative-delta insert candidate would
        # trip the non-negative CHECK before the conflict resolves.
        await db.execute(
            update(PlayerBalance)
            .where(PlayerBalance.steam_id == steam_id)
            .values(balance=target, updated_at=now)
        )
    await db.commit()
    return target


async def ledger_sum(db: AsyncSession, *, steam_id: int) -> int:
    """Sum of all ledger entries for a player — the authoritative balance."""
    res = await db.execute(
        select(func.coalesce(func.sum(BalanceLedger.amount), 0)).where(
            BalanceLedger.player_steam_id == steam_id
        )
    )
    return int(res.scalar_one())


async def load_wallet(
    db: AsyncSession,
    *,
    steam_id: int,
    limit: int = 50,
    before_id: int | None = None,
    topups_only: bool = False,
) -> tuple[int, list[BalanceLedger]]:
    """Balance + a page of ledger entries (newest first), keyset by ``id``.

    Commits, because lazily provisioning the wallet on read is a write.
    Returns ``(balance, entries)``; the caller derives the next cursor from
    the last entry's id. The returned ``balance`` is always the full total —
    ``topups_only`` filters only the entry page to site-action top-ups
    (positive movements that aren't skin disposals: wins, awards, votes, the
    starter bonus, admin grants — never ``sell`` / ``swap`` refunds, case
    opens, or upgrade fees).
    """
    await ensure_wallet(db, steam_id=steam_id)
    await db.commit()
    row = await db.get(PlayerBalance, steam_id)
    balance = int(row.balance) if row is not None else 0
    stmt = select(BalanceLedger).where(BalanceLedger.player_steam_id == steam_id)
    if topups_only:
        stmt = stmt.where(BalanceLedger.amount > 0, BalanceLedger.reason.notin_(("sell", "swap")))
    if before_id is not None:
        stmt = stmt.where(BalanceLedger.id < before_id)
    stmt = stmt.order_by(BalanceLedger.id.desc()).limit(limit)
    entries = list((await db.execute(stmt)).scalars().all())
    return balance, entries


__all__ = [
    "InsufficientFundsError",
    "credit",
    "debit",
    "ensure_wallet",
    "get_balance",
    "ledger_sum",
    "load_wallet",
    "set_balance",
]
