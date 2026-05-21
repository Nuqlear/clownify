"""grenade_entity_id

Phase 2: persist awpy's stable ``entity_id`` on every grenade-family row
(grenades, smokes, infernos, flashes) so the match-detail read path can
join smoke/inferno/flash events back to their originating grenade with
a single SQL lookup instead of the O(n*m) Python nested-loop heuristic
in ``services/match_detail.py``.

* Adds ``entity_id INT NULL`` to grenades, smokes, infernos, flashes.
* Adds composite index ``(match_id, round_number, entity_id)`` on
  grenades so the join is index-bound.

Old rows stay ``entity_id IS NULL`` until reparsed; admin can backfill
via ``POST /api/admin/reparse-completed``.

Revision ID: c2d4e9a1f053
Revises: 8a3f1e4b2c91
Create Date: 2026-05-21 17:30:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c2d4e9a1f053"
down_revision: Union[str, None] = "8a3f1e4b2c91"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_TABLES = ("grenades", "smokes", "infernos", "flashes")


def upgrade() -> None:
    for tbl in _TABLES:
        op.add_column(
            tbl,
            sa.Column("entity_id", sa.Integer(), nullable=True),
        )
    op.create_index(
        "ix_grenades_match_round_entity",
        "grenades",
        ["match_id", "round_number", "entity_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_grenades_match_round_entity", table_name="grenades")
    for tbl in _TABLES:
        op.drop_column(tbl, "entity_id")
