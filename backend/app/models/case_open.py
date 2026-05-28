"""Audit log of every case open.

One row per open: who, which case, what it cost, the granted skin
instance, and the server-side RNG inputs (``server_seed`` + ``nonce``,
with ``seed_hash`` published beforehand) so a draw can be audited after
the fact. The row id is also the idempotency anchor for the balance
debit (``balance_ledger.idempotency_key = case_open:{id}``).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class CaseOpen(Base):
    __tablename__ = "case_open"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    player_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("skin_case.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cost: Mapped[int] = mapped_column(BigInteger, nullable=False)
    granted_player_skin_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("player_skin.id", ondelete="SET NULL"),
        nullable=True,
    )

    # RNG audit trail.
    server_seed: Mapped[str] = mapped_column(String(64), nullable=False)
    nonce: Mapped[int] = mapped_column(Integer, nullable=False)
    seed_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
