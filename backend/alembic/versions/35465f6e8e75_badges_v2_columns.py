"""badges_v2_columns

Adds the columns needed by the v2 badge catalog:

- rounds.bomb_plant_steam_id + bomb_defuse_steam_id  (C4 courier, The Defuser)
- match_player_stats.seconds_alive  (Ancient One)
- match_player_stats.weapons_dropped_to_teammates  (Generous)
- match_player_stats.defuse_kits_purchased  (No Kit)

All new MPS columns default to 0 so existing rows backfill as no-op.
Re-parse populates the real values.

Revision ID: 35465f6e8e75
Revises: 5f8663f3d962
Create Date: 2026-05-20 22:39:01.660368+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '35465f6e8e75'
down_revision: Union[str, None] = '5f8663f3d962'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'rounds',
        sa.Column('bomb_plant_steam_id', sa.BigInteger(), nullable=True),
    )
    op.add_column(
        'rounds',
        sa.Column('bomb_defuse_steam_id', sa.BigInteger(), nullable=True),
    )
    op.add_column(
        'match_player_stats',
        sa.Column('seconds_alive', sa.Integer(), server_default='0', nullable=False),
    )
    op.add_column(
        'match_player_stats',
        sa.Column('weapons_dropped_to_teammates', sa.Integer(), server_default='0', nullable=False),
    )
    op.add_column(
        'match_player_stats',
        sa.Column('defuse_kits_purchased', sa.Integer(), server_default='0', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('match_player_stats', 'defuse_kits_purchased')
    op.drop_column('match_player_stats', 'weapons_dropped_to_teammates')
    op.drop_column('match_player_stats', 'seconds_alive')
    op.drop_column('rounds', 'bomb_defuse_steam_id')
    op.drop_column('rounds', 'bomb_plant_steam_id')
