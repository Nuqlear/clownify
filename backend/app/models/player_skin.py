"""An owned skin instance — one row per skin a player owns.

Distinct from ``skin_catalog`` (the definition): each owned instance
carries the rolled ``wear`` (float skin-condition, 0.0=Factory New →
1.0=Battle-Scarred) and pattern ``seed`` (0–1000), plus a StatTrak flag,
rolled at grant time by a case open / upgrade / starter grant.

Consumed (not deleted) when staked away in an upgrade or swapped for a
cheaper skin — ``consumed_at`` is set and an audit row keeps pointing at it
(``skin_upgrade_attempt`` for an upgrade; the ``swap`` ``balance_ledger``
refund for a swap), so "you traded X into Y" stays reconstructable.
Inventory and loadout queries filter ``consumed_at IS NULL``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SkinAcquiredVia(StrEnum):
    CASE = "case"
    UPGRADE = "upgrade"
    GRANT = "grant"
    STARTER = "starter"
    SWAP = "swap"


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PlayerSkin(Base):
    __tablename__ = "player_skin"
    __table_args__ = (
        CheckConstraint("wear >= 0.0 AND wear <= 1.0", name="ck_player_skin_wear_range"),
        CheckConstraint(
            "acquired_via IN ('case', 'upgrade', 'grant', 'starter', 'swap')",
            name="ck_player_skin_acquired_via",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    player_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    catalog_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("skin_catalog.id", ondelete="RESTRICT"),
        nullable=False,
    )

    wear: Mapped[float] = mapped_column(Float, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    stattrak: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Snapshot of this instance's market price at grant time, from its rolled
    # wear bucket (see app.skins.pricing). Drives sell value + upgrade stake.
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)

    acquired_via: Mapped[str] = mapped_column(String(16), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    # Set when staked away in an upgrade (soft-delete for audit).
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
