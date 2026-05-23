"""Detected highlight candidates."""

from __future__ import annotations

from sqlalchemy import BigInteger, CheckConstraint, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class HighlightCandidate(Base):
    __tablename__ = "highlight_candidates"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)

    # Detection rule identifier, e.g. "ace", "clutch_1v3_won", "wallbang_multi"
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    player_steam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)

    tick_start: Mapped[int] = mapped_column(Integer, nullable=False)
    tick_end: Mapped[int] = mapped_column(Integer, nullable=False)

    description: Mapped[str | None] = mapped_column(String(256), nullable=True)

    # positive | lowlight | neutral — see rework-highlight-catalog/design.md D4
    polarity: Mapped[str] = mapped_column(
        String(16), nullable=False, default="positive", server_default="positive"
    )
    base_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    context_multiplier: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.0, server_default="1.0"
    )
    significance_score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "polarity IN ('positive', 'lowlight', 'neutral')",
            name="ck_highlights_polarity",
        ),
    )


Index("ix_highlights_match", HighlightCandidate.match_id)
Index(
    "ix_highlights_match_score", HighlightCandidate.match_id, HighlightCandidate.significance_score
)
Index(
    "ix_highlights_match_polarity_score",
    HighlightCandidate.match_id,
    HighlightCandidate.polarity,
    HighlightCandidate.significance_score,
)
Index("ix_highlights_player", HighlightCandidate.player_steam_id)
