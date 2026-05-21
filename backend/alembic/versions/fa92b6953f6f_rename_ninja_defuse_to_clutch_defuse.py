"""rename_ninja_defuse_to_clutch_defuse

Backfills existing highlight_candidates rows from the old enum value
``ninja_defuse`` to the new ``clutch_defuse``. Pure data migration —
no schema change.

Revision ID: fa92b6953f6f
Revises: 4b54d03fb142
Create Date: 2026-05-21 09:07:56.816695+00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = 'fa92b6953f6f'
down_revision: Union[str, None] = '4b54d03fb142'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE highlight_candidates "
        "SET type = 'clutch_defuse', "
        "    description = REPLACE(description, 'Ninja defuse', 'Clutch defuse') "
        "WHERE type = 'ninja_defuse'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE highlight_candidates "
        "SET type = 'ninja_defuse', "
        "    description = REPLACE(description, 'Clutch defuse', 'Ninja defuse') "
        "WHERE type = 'clutch_defuse'"
    )
