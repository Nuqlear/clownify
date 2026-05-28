"""allow 'swap' for player_skin.acquired_via + balance_ledger.reason

The swap feature trades an owned skin for a cheaper catalog skin and
refunds the price difference. The granted instance records its
provenance as 'swap' (player_skin.acquired_via) and the refund posts a
'swap' ledger row (balance_ledger.reason), so both CHECK constraints
must accept the new value.

Revision ID: b7e4d1f3a2c9
Revises: c5d8e2f1a3b6
Create Date: 2026-05-28 00:00:00.000000+00:00
"""

from typing import Sequence, Union

from alembic import op


revision: str = "b7e4d1f3a2c9"
down_revision: Union[str, None] = "c5d8e2f1a3b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_player_skin_acquired_via", "player_skin", type_="check")
    op.create_check_constraint(
        "ck_player_skin_acquired_via",
        "player_skin",
        "acquired_via IN ('case', 'upgrade', 'grant', 'starter', 'swap')",
    )
    op.drop_constraint("ck_balance_ledger_reason", "balance_ledger", type_="check")
    op.create_check_constraint(
        "ck_balance_ledger_reason",
        "balance_ledger",
        "reason IN ('win', 'draw', 'crown', 'clown', 'vote', 'starter', "
        "'sell', 'admin', 'case_open', 'upgrade_fee', 'swap')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_balance_ledger_reason", "balance_ledger", type_="check")
    op.create_check_constraint(
        "ck_balance_ledger_reason",
        "balance_ledger",
        "reason IN ('win', 'draw', 'crown', 'clown', 'vote', 'starter', "
        "'sell', 'admin', 'case_open', 'upgrade_fee')",
    )
    op.drop_constraint("ck_player_skin_acquired_via", "player_skin", type_="check")
    op.create_check_constraint(
        "ck_player_skin_acquired_via",
        "player_skin",
        "acquired_via IN ('case', 'upgrade', 'grant', 'starter')",
    )
