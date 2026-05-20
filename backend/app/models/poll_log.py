"""Steady-state poll history per friend.

Each row records one (per-friend) poll attempt: when, status, error, and how
many new matches it discovered. Powers the admin "last poll" status panel.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PollLog(Base):
    __tablename__ = "poll_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    steam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("players.steam_id", ondelete="CASCADE"), nullable=False
    )
    tick_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # "ok" or "error"
    error_message: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    new_matches_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


Index("ix_poll_log_steam_tick", PollLog.steam_id, PollLog.tick_at.desc())
