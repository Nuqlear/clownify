"""Join table: who played in which match, on which side."""

from __future__ import annotations

from sqlalchemy import BigInteger, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class MatchPlayer(Base):
    __tablename__ = "match_players"

    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), primary_key=True
    )
    steam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("players.steam_id", ondelete="CASCADE"), primary_key=True
    )

    side_start: Mapped[str | None] = mapped_column(String(4), nullable=True)  # "T" or "CT"
    team_score: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Premier rank delta (extraction is best-effort — see design.md open question)
    premier_rank_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    premier_rank_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
