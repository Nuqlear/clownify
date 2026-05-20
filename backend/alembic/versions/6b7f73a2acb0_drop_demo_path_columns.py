"""drop_demo_path_columns

Demos now live in S3 (SeaweedFS). The local filesystem paths previously
stored on `matches` are no longer meaningful — the key is derivable from
``steam_match_id``. Drops both columns; data loss is intentional.

Revision ID: 6b7f73a2acb0
Revises: f04c2809b9b9
Create Date: 2026-05-20 13:37:31.512518+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6b7f73a2acb0"
down_revision: Union[str, None] = "f04c2809b9b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("matches", "demo_path")
    op.drop_column("matches", "demo_path_compressed")


def downgrade() -> None:
    op.add_column(
        "matches",
        sa.Column("demo_path_compressed", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "matches",
        sa.Column("demo_path", sa.String(length=512), nullable=True),
    )
