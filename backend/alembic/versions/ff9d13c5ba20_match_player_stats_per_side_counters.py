"""match_player_stats_per_side_counters

Revision ID: ff9d13c5ba20
Revises: 927e34c756c9
Create Date: 2026-05-21 11:02:22.286148+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'ff9d13c5ba20'
down_revision: Union[str, None] = '927e34c756c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


PER_SIDE_COLUMNS = (
    "t_rounds",
    "ct_rounds",
    "t_round_wins",
    "ct_round_wins",
    "t_kills",
    "ct_kills",
    "t_deaths",
    "ct_deaths",
    "t_damage_dealt",
    "ct_damage_dealt",
    "t_opening_kills",
    "ct_opening_kills",
    "t_opening_deaths",
    "ct_opening_deaths",
)


def upgrade() -> None:
    for col in PER_SIDE_COLUMNS:
        op.add_column(
            "match_player_stats",
            sa.Column(col, sa.Integer(), nullable=True),
        )


def downgrade() -> None:
    for col in reversed(PER_SIDE_COLUMNS):
        op.drop_column("match_player_stats", col)
