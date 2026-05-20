"""highlight_polarity_and_weights

Adds polarity / base_score / context_multiplier to highlight_candidates per
rework-highlight-catalog. Backfills existing rows so base_score equals the
prior significance_score and context_multiplier is 1.0 (no-op multiplier).
All existing rows are polarity='positive' because the prior catalog only
emitted positive highlights.

Revision ID: e2299f526153
Revises: 1f8b797802b5
Create Date: 2026-05-20 20:20:39.128929+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e2299f526153'
down_revision: Union[str, None] = '1f8b797802b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'highlight_candidates',
        sa.Column('polarity', sa.String(length=16), server_default='positive', nullable=False),
    )
    op.add_column(
        'highlight_candidates',
        sa.Column('base_score', sa.Integer(), server_default='0', nullable=False),
    )
    op.add_column(
        'highlight_candidates',
        sa.Column('context_multiplier', sa.Float(), server_default='1.0', nullable=False),
    )
    op.create_check_constraint(
        'ck_highlights_polarity',
        'highlight_candidates',
        "polarity IN ('positive', 'lowlight', 'neutral')",
    )
    # Backfill: existing rows preserve their visible score. base_score becomes
    # the old significance_score; context_multiplier stays 1.0 so the visible
    # significance_score is unchanged.
    op.execute(
        "UPDATE highlight_candidates "
        "SET base_score = significance_score "
        "WHERE base_score = 0 AND significance_score <> 0"
    )
    op.create_index(
        'ix_highlights_match_polarity_score',
        'highlight_candidates',
        ['match_id', 'polarity', 'significance_score'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_highlights_match_polarity_score', table_name='highlight_candidates')
    op.drop_constraint('ck_highlights_polarity', 'highlight_candidates', type_='check')
    op.drop_column('highlight_candidates', 'context_multiplier')
    op.drop_column('highlight_candidates', 'base_score')
    op.drop_column('highlight_candidates', 'polarity')
