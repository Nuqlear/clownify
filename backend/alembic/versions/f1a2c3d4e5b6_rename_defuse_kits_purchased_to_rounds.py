"""rename defuse_kits_purchased to defuse_kit_rounds

The column used to count ``item_purchase`` events whose item contained
"defuse". That over-counted badly — refund/rebuy churn fired multiple
purchase rows per net kit, so stored values routinely exceeded the number
of CT rounds a player even played (e.g. 17 in a 24-round match, ceiling 12).

The stat now counts rounds the player *held* a kit during live play
(max has_defuser over [freeze-end, round-end]); see
``app.analysis.stats.kit``. Renamed to match the new meaning. Values are
recomputed on re-parse — this migration only renames the column, preserving
existing rows until they're re-parsed.

Hand-written rename (autogenerate would emit drop+add and lose data, plus
the usual spurious partition/index ops — see the CLAUDE.md autogen gotcha).

Revision ID: f1a2c3d4e5b6
Revises: 694477e1a935
Create Date: 2026-05-25 00:00:00.000000+00:00
"""

from typing import Sequence, Union

from alembic import op


revision: str = "f1a2c3d4e5b6"
down_revision: Union[str, None] = "694477e1a935"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "match_player_stats",
        "defuse_kits_purchased",
        new_column_name="defuse_kit_rounds",
    )


def downgrade() -> None:
    op.alter_column(
        "match_player_stats",
        "defuse_kit_rounds",
        new_column_name="defuse_kits_purchased",
    )
