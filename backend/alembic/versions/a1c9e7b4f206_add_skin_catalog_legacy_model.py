"""add skin_catalog.legacy_model

CS2 skins authored for the old CS:GO weapon model ("legacy model") render on
weapon bodygroup body,1. The in-match clownify-skins plugin must switch the
weapon to that bodygroup for these skins, or the paint kit UV-maps onto the
new-model geometry and lands in the wrong places (misplaced / partial paint).
This column carries the ByMykel CSGO-API `legacy_model` flag so the loadout
endpoint can tell the plugin which bodygroup to use. Defaults to false; the
seed job repopulates the real values on the next catalog sync.

Revision ID: a1c9e7b4f206
Revises: b7e4d1f3a2c9
Create Date: 2026-05-30 00:00:00.000000+00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a1c9e7b4f206"
down_revision: Union[str, None] = "b7e4d1f3a2c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "skin_catalog",
        sa.Column(
            "legacy_model",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("skin_catalog", "legacy_model")
