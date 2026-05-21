"""match_status_check_constraints

Adds CHECK constraints on ``matches.download_status`` and ``matches.analysis_status``
that mirror the ``DownloadStatus`` / ``AnalysisStatus`` StrEnums in
``app.models.match_status``. Before this migration the columns were
``VARCHAR(16)`` with allowed values documented only in a (drift-prone)
code comment.

Revision ID: 593b2396e816
Revises: ff9d13c5ba20
Create Date: 2026-05-21 13:38:59.810839+00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = '593b2396e816'
down_revision: Union[str, None] = 'ff9d13c5ba20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Keep these in sync with ``app.models.match_status``.
_DOWNLOAD_STATES = (
    "pending", "queued", "downloading", "complete", "failed", "skipped", "cancelled",
)
_ANALYSIS_STATES = (
    "pending", "running", "complete", "failed", "skipped", "cancelled",
)


def _quoted_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.create_check_constraint(
        "ck_matches_download_status_allowed",
        "matches",
        f"download_status IN ({_quoted_in(_DOWNLOAD_STATES)})",
    )
    op.create_check_constraint(
        "ck_matches_analysis_status_allowed",
        "matches",
        f"analysis_status IN ({_quoted_in(_ANALYSIS_STATES)})",
    )


def downgrade() -> None:
    op.drop_constraint("ck_matches_analysis_status_allowed", "matches", type_="check")
    op.drop_constraint("ck_matches_download_status_allowed", "matches", type_="check")
