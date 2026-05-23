"""Per-match per-player inhouse rating delta history.

UNIQUE (match_id, player_steam_id) so idempotent ON CONFLICT DO NOTHING
inserts in ``rating_service.apply_inhouse_rating`` keep re-parses from
double-applying deltas.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class InhouseRatingHistory(Base):
    __tablename__ = "inhouse_rating_history"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    season_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("inhouse_seasons.id", ondelete="CASCADE"),
        nullable=False,
    )
    player_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        nullable=False,
    )
    match_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
        nullable=False,
    )

    rating_before: Mapped[int] = mapped_column(Integer, nullable=False)
    rating_after: Mapped[int] = mapped_column(Integer, nullable=False)
    delta: Mapped[int] = mapped_column(Integer, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
