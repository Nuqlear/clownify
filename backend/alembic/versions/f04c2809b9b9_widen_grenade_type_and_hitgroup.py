"""widen_grenade_type_and_hitgroup

Real CS2 demos surface grenade type strings like "incendiarygrenade" (17
chars) — too long for our original VARCHAR(16). Bump both grenade_type and
hitgroup to VARCHAR(32) defensively.

(Autogenerate also flagged a handful of index drops as "missing from the
model"; those indexes are real and defined via standalone `Index(...)`
constructors in the model modules, not via `__table_args__`, which autogen
doesn't see. Those drops are removed from this migration so the existing
indexes survive.)

Revision ID: f04c2809b9b9
Revises: 0001
Create Date: 2026-05-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f04c2809b9b9"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "damages",
        "hitgroup",
        existing_type=sa.VARCHAR(length=16),
        type_=sa.String(length=32),
        existing_nullable=True,
    )
    op.alter_column(
        "grenades",
        "grenade_type",
        existing_type=sa.VARCHAR(length=16),
        type_=sa.String(length=32),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "grenades",
        "grenade_type",
        existing_type=sa.String(length=32),
        type_=sa.VARCHAR(length=16),
        existing_nullable=False,
    )
    op.alter_column(
        "damages",
        "hitgroup",
        existing_type=sa.String(length=32),
        type_=sa.VARCHAR(length=16),
        existing_nullable=True,
    )
