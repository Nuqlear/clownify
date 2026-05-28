"""Frozen crown / clown awards for a settled inhouse match.

Awards are normally *derived* live from votes (``app.inhouse.awards``),
which means they can flip as votes arrive. Currency, though, must be paid
exactly once against a stable result — so settlement freezes a match's
awards into this row and the balance credit keys off it.

One row per match (PK = ``match_id``). ``settled_at`` marks the freeze;
``crown_steam_id`` / ``clown_steam_id`` are the frozen winners (NULL if a
category never reached quorum). After this row exists the awards are
locked for payout purposes even if later votes would change the live
derivation.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class InhouseAwardSettlement(Base):
    __tablename__ = "inhouse_award_settlement"

    match_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
        primary_key=True,
    )
    settled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    crown_steam_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="SET NULL"),
        nullable=True,
    )
    clown_steam_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="SET NULL"),
        nullable=True,
    )
