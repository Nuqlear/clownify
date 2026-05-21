"""match_analysis_started_at

Adds ``matches.analysis_started_at`` so the parser-worker can detect zombie
'running' rows (worker died mid-parse) and reset them via the periodic
stale-claim sweep.

Revision ID: a156cb5e7dbf
Revises: 35465f6e8e75
Create Date: 2026-05-21 00:28:57.000559+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a156cb5e7dbf'
down_revision: Union[str, None] = '35465f6e8e75'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'matches',
        sa.Column('analysis_started_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('matches', 'analysis_started_at')
