"""A player's equipped skin per weapon — the source of truth for what
loads in an inhouse match.

Composite PK ``(player_steam_id, weapon_defindex)`` enforces "at most one
equipped skin per weapon" directly. Points at an owned ``player_skin``;
equipping a different instance for the same weapon overwrites this row.
A weapon with no row falls back to the default (vanilla) skin.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PlayerLoadout(Base):
    __tablename__ = "player_loadout"

    player_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        primary_key=True,
    )
    weapon_defindex: Mapped[int] = mapped_column(Integer, primary_key=True)
    player_skin_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("player_skin.id", ondelete="CASCADE"),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )
