"""parse_hardening_phase0

Phase 0 of the demo parse + persistence hardening:

* Adds 4 partial indexes on ``matches`` matching the exact predicates used
  by the parser-worker claim and zombie-sweep queries. Before this the
  only ``matches`` index was on ``played_at`` (from 0001_initial), so
  claim polling fell back to a seq-scan once the table grew.
* Adds ``matches.parser_version`` so future schema/derivation bumps can be
  reparsed selectively (``WHERE parser_version < CURRENT_PARSER_VERSION``).

Revision ID: 8a3f1e4b2c91
Revises: 593b2396e816
Create Date: 2026-05-21 16:00:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8a3f1e4b2c91"
down_revision: Union[str, None] = "593b2396e816"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "matches",
        sa.Column(
            "parser_version",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )

    # Parser-claim hot set: pending parse, download complete, oldest first.
    op.create_index(
        "ix_matches_parse_claim",
        "matches",
        ["played_at"],
        unique=False,
        postgresql_where=sa.text(
            "analysis_status = 'pending' AND download_status = 'complete'"
        ),
    )
    # Download-claim hot set: queued downloads, oldest first.
    op.create_index(
        "ix_matches_download_claim",
        "matches",
        ["played_at"],
        unique=False,
        postgresql_where=sa.text("download_status = 'queued'"),
    )
    # Parse zombie sweep: matches stuck in 'running'.
    op.create_index(
        "ix_matches_running_sweep",
        "matches",
        ["analysis_started_at"],
        unique=False,
        postgresql_where=sa.text("analysis_status = 'running'"),
    )
    # Download zombie sweep: matches stuck in 'downloading'.
    op.create_index(
        "ix_matches_downloading_sweep",
        "matches",
        ["download_started_at"],
        unique=False,
        postgresql_where=sa.text("download_status = 'downloading'"),
    )


def downgrade() -> None:
    op.drop_index("ix_matches_downloading_sweep", table_name="matches")
    op.drop_index("ix_matches_running_sweep", table_name="matches")
    op.drop_index("ix_matches_download_claim", table_name="matches")
    op.drop_index("ix_matches_parse_claim", table_name="matches")
    op.drop_column("matches", "parser_version")
