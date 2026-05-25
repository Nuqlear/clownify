"""A single rostered player's current map vote for one selection step.

Used by both selection modes:

  * ``veto`` — the map a player wants banned in the current ban step.
    ``step`` is the 0-based ban index (= ``len(veto_banned_maps)`` when the
    vote is cast), so each ban round has its own vote set.
  * ``vote`` — the map a player wants to play. Always ``step=0`` (single
    round).

UNIQUE (lobby_id, step, player_steam_id) makes a vote change an idempotent
``ON CONFLICT DO UPDATE`` upsert (one current vote per player per step) and
guards against double-counting under concurrent casts — the same idempotency
discipline as ``inhouse_rating_history``.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class InhouseLobbyMapVote(Base):
    __tablename__ = "inhouse_lobby_map_votes"
    __table_args__ = (
        UniqueConstraint(
            "lobby_id",
            "step",
            "player_steam_id",
            name="uq_inhouse_lobby_map_votes_lobby_step_player",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lobby_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("inhouse_lobbies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # 0-based selection step. Veto: the ban-round index. Vote: always 0.
    step: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    player_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        nullable=False,
    )
    map: Mapped[str] = mapped_column(String(32), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )
