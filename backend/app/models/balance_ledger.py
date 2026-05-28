"""Append-only ledger of every virtual-currency movement.

Source of truth for a player's balance (``player_balance`` is the
materialized sum). Positive ``amount`` = credit, negative = debit.

Idempotency is enforced by ``idempotency_key`` (UNIQUE, nullable). Each
cause builds a deterministic key so retries / re-parses can't double-post:

* win/draw:   ``match:{match_id}:{steam_id}:{reason}``
* crown/clown ``award:{match_id}:{reason}`` (one per match per category,
              independent of which player ends up the awardee)
* starter:    ``starter:{steam_id}`` (one-time grant)
* case open:  ``case_open:{case_open_id}``
* upgrade fee ``upgrade:{skin_upgrade_attempt_id}``
* swap:       ``swap:{stake_player_skin_id}`` (the consumed skin, one refund)

Postgres treats NULLs as distinct, so rows that genuinely don't need a
key (none today) could omit it without colliding. We always set one.
``match_id`` / ``ref_type`` / ``ref_id`` are audit breadcrumbs, not the
dedupe mechanism.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class BalanceReason(StrEnum):
    WIN = "win"
    DRAW = "draw"
    CROWN = "crown"
    CLOWN = "clown"
    VOTE = "vote"
    STARTER = "starter"
    SELL = "sell"
    ADMIN = "admin"
    CASE_OPEN = "case_open"
    UPGRADE_FEE = "upgrade_fee"
    SWAP = "swap"


# Reasons that credit the player (positive amount). The rest debit.
EARN_REASONS: frozenset[BalanceReason] = frozenset(
    {
        BalanceReason.WIN,
        BalanceReason.DRAW,
        BalanceReason.CROWN,
        BalanceReason.CLOWN,
        BalanceReason.VOTE,
        BalanceReason.SELL,
        BalanceReason.SWAP,
    }
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class BalanceLedger(Base):
    __tablename__ = "balance_ledger"
    __table_args__ = (
        CheckConstraint(
            "reason IN ('win', 'draw', 'crown', 'clown', 'vote', 'starter', "
            "'sell', 'admin', 'case_open', 'upgrade_fee', 'swap')",
            name="ck_balance_ledger_reason",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    player_steam_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("players.steam_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Signed: credit > 0, debit < 0.
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(String(16), nullable=False)

    # Audit breadcrumbs (not the dedupe key).
    match_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("matches.steam_match_id", ondelete="SET NULL"),
        nullable=True,
    )
    ref_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ref_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    # Dedupe anchor — see module docstring.
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
