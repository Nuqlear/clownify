"""Per-player virtual currency balance (materialized running total).

One row per player, all-time (never reset by season — design decision:
all-time single balance). The authoritative source is the append-only
``balance_ledger``; this row is the materialized sum, kept in lock-step
inside the same transaction as every ledger write so reads and the
atomic guarded debit (``WHERE balance >= :cost``) don't have to re-sum
the ledger.

Invariant: ``player_balance.balance == SUM(balance_ledger.amount)`` for
the player. A CHECK keeps it non-negative — the guarded debit makes
overspend unreachable, the constraint is the safety net.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PlayerBalance(Base):
    __tablename__ = "player_balance"
    __table_args__ = (CheckConstraint("balance >= 0", name="ck_player_balance_non_negative"),)

    steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        primary_key=True,
    )
    balance: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )
