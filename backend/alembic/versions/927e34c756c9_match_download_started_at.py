"""match_download_started_at

Adds ``matches.download_started_at`` so the parser-worker's zombie sweep
can tell an in-flight download apart from one that died mid-flight.
Mirrors the existing ``analysis_started_at`` column on the parse side.

Revision ID: 927e34c756c9
Revises: fa92b6953f6f
Create Date: 2026-05-21 09:10:47.409830+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '927e34c756c9'
down_revision: Union[str, None] = 'fa92b6953f6f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "matches",
        sa.Column("download_started_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("matches", "download_started_at")
