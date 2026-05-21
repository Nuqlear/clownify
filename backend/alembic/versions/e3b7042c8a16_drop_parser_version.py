"""drop_parser_version

Removes ``matches.parser_version`` (added in 8a3f1e4b2c91) and the
``stale_only`` reparse path that used it. Versioning was introduced as
a primitive for targeted backfills after derivation changes, but in
practice ``POST /api/admin/reparse-completed`` over the whole corpus is
cheap enough for the friend-group scale and the version column was
overhead without payoff.

Other Phase 0 additions (partial claim/sweep indexes, the broadened
do_download exception handling, the ``download_attempts`` increment)
stay — they're independent of versioning.

Revision ID: e3b7042c8a16
Revises: d7a8c5b91f24
Create Date: 2026-05-21 19:30:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e3b7042c8a16"
down_revision: Union[str, None] = "d7a8c5b91f24"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("matches", "parser_version")


def downgrade() -> None:
    op.add_column(
        "matches",
        sa.Column(
            "parser_version",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
