"""A single player's clown / MVP vote for one inhouse match.

Post-match, every participant of an inhouse match may nominate one other
participant as the match's "clown" and one as its "mvp". Each vote is one row;
casting a different target is an idempotent ``ON CONFLICT DO UPDATE`` upsert
keyed on ``(match_id, voter_steam_id, category)`` — one current vote per voter
per category — the same idempotency discipline as ``inhouse_lobby_map_votes``
and ``inhouse_rating_history``.

The awarded clown / mvp (at most one each per match) is *derived* from these
rows by ``app.inhouse.awards.resolve_awards`` — never stored — so the result
recomputes live as votes change. Voting is inhouse-only; the eligibility
(participant, not self) is enforced in ``app.services.match_votes``.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

CLOWN = "clown"
MVP = "mvp"
CATEGORIES = (CLOWN, MVP)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class InhouseMatchVote(Base):
    __tablename__ = "inhouse_match_votes"
    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "voter_steam_id",
            "category",
            name="uq_inhouse_match_votes_match_voter_category",
        ),
        CheckConstraint(
            "category IN ('clown', 'mvp')",
            name="ck_inhouse_match_votes_category",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("matches.steam_match_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    voter_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        nullable=False,
    )
    # "clown" | "mvp"
    category: Mapped[str] = mapped_column(String(8), nullable=False)
    target_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )
