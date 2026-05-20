"""phase2_share_code_match_type_onboarding_walked

Adds the columns Phase 2 needs to track every match the chain sees (not
just the ones we auto-ingest) and to distinguish first-time onboarding
walks from steady-state polls.

Revision ID: 1f8b797802b5
Revises: 6b7f73a2acb0
Create Date: 2026-05-20 14:34:21.583934+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "1f8b797802b5"
down_revision: Union[str, None] = "6b7f73a2acb0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("matches", sa.Column("share_code", sa.String(length=64), nullable=True))
    op.add_column("matches", sa.Column("match_type", sa.String(length=16), nullable=True))
    op.add_column(
        "player_credentials",
        sa.Column(
            "onboarding_walked", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    # Existing credentials predate the onboarding-walk flow; treat them as
    # already walked so we don't re-ingest their full history.
    op.execute("UPDATE player_credentials SET onboarding_walked = TRUE")
    op.alter_column("player_credentials", "onboarding_walked", server_default=None)


def downgrade() -> None:
    op.drop_column("player_credentials", "onboarding_walked")
    op.drop_column("matches", "match_type")
    op.drop_column("matches", "share_code")
