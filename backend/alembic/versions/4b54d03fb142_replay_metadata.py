"""replay_metadata

Adds the columns the 2D replay needs to render correctly:

* ``tick_snapshots.is_alive`` — boolean per-snapshot, defaults True so old
  rows (written before the parser captured ``is_alive``) keep rendering as
  alive. Once a match is re-parsed the column carries the real flag.

* ``rounds.start_tick`` / ``rounds.end_tick`` — round bounds in demo-tick
  units. Used by the pistol-MVP highlight emitter and by the tick-range
  API to clamp whole-round windows.

Also includes a one-off fixup for ``highlight_candidates`` rows where
``type='pistol_round_mvp'`` was written with ``tick_start=0``. We replace
``tick_start``/``tick_end`` with the round's actual kill-tick bounds so
the replay loads the right slice without re-parse.

Revision ID: 4b54d03fb142
Revises: a156cb5e7dbf
Create Date: 2026-05-21 01:21:19.238925+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '4b54d03fb142'
down_revision: Union[str, None] = 'a156cb5e7dbf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'tick_snapshots',
        sa.Column('is_alive', sa.Boolean(), nullable=False, server_default=sa.text('true')),
    )
    op.add_column('rounds', sa.Column('start_tick', sa.Integer(), nullable=True))
    op.add_column('rounds', sa.Column('end_tick', sa.Integer(), nullable=True))

    # Fix-up: pistol_round_mvp highlights written before the emitter took
    # round bounds into account stored (tick_start=0, tick_end=duration*64).
    # Replace them with the actual kill-tick span from that round so the
    # replay clicks through to the correct moment instead of the demo's
    # opening seconds. Wrap the buffer (~6s before first kill, ~5s after
    # last) into the new span so the player has context.
    op.execute(
        """
        UPDATE highlight_candidates h
        SET tick_start = GREATEST(0, sub.min_tick - 384),
            tick_end   = sub.max_tick + 320
        FROM (
            SELECT k.match_id, k.round_number,
                   MIN(k.tick) AS min_tick,
                   MAX(k.tick) AS max_tick
            FROM kills k
            GROUP BY k.match_id, k.round_number
        ) AS sub
        WHERE h.type = 'pistol_round_mvp'
          AND h.tick_start = 0
          AND sub.match_id = h.match_id
          AND sub.round_number = h.round_number;
        """
    )


def downgrade() -> None:
    op.drop_column('tick_snapshots', 'is_alive')
    op.drop_column('rounds', 'end_tick')
    op.drop_column('rounds', 'start_tick')
    # The pistol_round_mvp tick fix-up is non-destructive (replaces a known
    # wrong value with a derived one); we don't restore the wrong values.
