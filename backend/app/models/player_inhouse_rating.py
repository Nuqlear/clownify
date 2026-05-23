"""Per-(season, player) inhouse ELO rating.

Composite PK ``(season_id, player_steam_id)``. A new season starts with
no rows — the first inhouse match in that season inserts fresh rating
1000 rows for each participant. Past-season rows remain immutable.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PlayerInhouseRating(Base):
    __tablename__ = "player_inhouse_rating"

    season_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("inhouse_seasons.id", ondelete="CASCADE"),
        primary_key=True,
    )
    player_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        primary_key=True,
    )

    rating: Mapped[int] = mapped_column(Integer, default=1000, nullable=False)
    games_played: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )
