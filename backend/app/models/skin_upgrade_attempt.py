"""Audit log of every skin-upgrade attempt.

A player stakes an owned skin plus a fee to attempt an upgrade to a
higher-value target. Success probability is server-computed from the
value ratio and a house edge. On success the stake is consumed and a
target instance is granted; on failure the stake is consumed and nothing
is granted. Every attempt — win or lose — writes one row here, with the
RNG inputs (``server_seed`` + ``nonce`` + ``roll``) for auditability. The
row id anchors the balance-fee debit
(``balance_ledger.idempotency_key = upgrade:{id}``).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class SkinUpgradeAttempt(Base):
    __tablename__ = "skin_upgrade_attempt"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    player_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # The staked (consumed) instance and the target definition.
    stake_player_skin_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("player_skin.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_catalog_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("skin_catalog.id", ondelete="RESTRICT"),
        nullable=False,
    )
    fee: Mapped[int] = mapped_column(BigInteger, nullable=False)
    success_probability: Mapped[float] = mapped_column(Float, nullable=False)
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Granted only on success.
    granted_player_skin_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("player_skin.id", ondelete="SET NULL"),
        nullable=True,
    )

    # RNG audit trail. ``roll`` is the [0,1) draw compared against
    # ``success_probability``.
    server_seed: Mapped[str] = mapped_column(String(64), nullable=False)
    nonce: Mapped[int] = mapped_column(Integer, nullable=False)
    seed_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    roll: Mapped[float] = mapped_column(Float, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
