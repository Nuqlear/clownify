"""Player identity table.

Every SteamID we've ever encountered lives here, regardless of friend status.
The admin-marked subset is identified by `is_friend = True`; the admin role
(who can manage the allow-list, ingest, and inhouse league) is the further
subset flagged `is_admin = True`. Steam profile data (name, avatar, VAC
status) is cached here and refreshed lazily.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Player(Base):
    __tablename__ = "players"

    steam_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    # Cached Steam Web API fields
    display_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    vac_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_summary_refresh: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Allow-list flag + admin-set alias
    is_friend: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Admin role: who can manage players, ingest config, and the inhouse
    # league. A strict subset of friends (the API enforces admin ⊆ friend).
    # The optional ADMIN_STEAMID env is a break-glass bootstrap admin treated
    # as admin even when this flag is False (see auth.dependencies).
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    alias: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Timestamps
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
