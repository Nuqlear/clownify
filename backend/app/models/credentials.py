"""Encrypted Premier auth-code + share-code per friend.

Auth code and latest share code are Fernet-encrypted at rest. Decryption only
happens inside the ingest bot process at the moment of use.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PlayerCredentials(Base):
    __tablename__ = "player_credentials"

    steam_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("players.steam_id", ondelete="CASCADE"), primary_key=True
    )

    # Fernet ciphertexts (URL-safe base64). NOT cleartext under any circumstance.
    auth_code_encrypted: Mapped[str | None] = mapped_column(String(512), nullable=True)
    latest_share_code_encrypted: Mapped[str | None] = mapped_column(String(512), nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    codes_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    # False until the first chain walk has fast-forwarded the cursor past
    # all of the friend's historical matches without ingesting any of them
    # (we don't want to backfill demos for games played before signup).
    # Once True, steady-state polls insert every new share code as
    # ``download_status='queued'`` for parser-worker to download + parse.
    onboarding_walked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
