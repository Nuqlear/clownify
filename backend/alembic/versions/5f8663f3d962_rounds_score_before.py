"""rounds_score_before

Adds t_score_before / ct_score_before columns to rounds for the
context-weight computation in rework-highlight-catalog. Backfills existing
rows via a window function that walks rounds per match in round_number order
and produces the running totals as of the start of each round.

Revision ID: 5f8663f3d962
Revises: e2299f526153
Create Date: 2026-05-20 20:22:39.069721+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '5f8663f3d962'
down_revision: Union[str, None] = 'e2299f526153'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'rounds',
        sa.Column('t_score_before', sa.Integer(), server_default='0', nullable=False),
    )
    op.add_column(
        'rounds',
        sa.Column('ct_score_before', sa.Integer(), server_default='0', nullable=False),
    )
    # Backfill existing rounds. For each match, walk in round_number order
    # and accumulate. ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING gives
    # the sum of all prior rows (the score going INTO this round).
    op.execute(
        """
        WITH numbered AS (
            SELECT
                match_id,
                round_number,
                COALESCE(SUM(CASE WHEN winner_side = 'T' THEN 1 ELSE 0 END) OVER (
                    PARTITION BY match_id
                    ORDER BY round_number
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ), 0) AS t_before,
                COALESCE(SUM(CASE WHEN winner_side = 'CT' THEN 1 ELSE 0 END) OVER (
                    PARTITION BY match_id
                    ORDER BY round_number
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ), 0) AS ct_before
            FROM rounds
        )
        UPDATE rounds r
        SET t_score_before = n.t_before,
            ct_score_before = n.ct_before
        FROM numbered n
        WHERE r.match_id = n.match_id AND r.round_number = n.round_number
        """
    )


def downgrade() -> None:
    op.drop_column('rounds', 'ct_score_before')
    op.drop_column('rounds', 't_score_before')
