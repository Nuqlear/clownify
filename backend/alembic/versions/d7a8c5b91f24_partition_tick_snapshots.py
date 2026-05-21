"""partition_tick_snapshots

Phase 2.5: convert ``tick_snapshots`` to a HASH-partitioned table on
``match_id`` with 16 partitions.

``tick_snapshots`` is the only table heading toward billions of rows
(~150k rows/match). Doing the partition migration *while the table is
small* (~tens of thousands of rows at current corpus size) is essentially
free; doing it later (once it has 100M+ rows) requires a multi-hour
``INSERT ... SELECT`` with a read freeze. Downside is a one-time
commitment to N=16 partitions — small enough that ``\\dt+`` output
stays readable, large enough that no single partition is a bottleneck
at any realistic friend-group scale.

The PK ``(match_id, tick, steam_id)`` already starts with the partition
key so it propagates cleanly to children. Indexes on the parent
partitioned table auto-instantiate on every partition (PG10+).

Procedure:
  1. Rename existing ``tick_snapshots`` → ``tick_snapshots_legacy``.
  2. Create new partitioned ``tick_snapshots`` (PARTITION BY HASH).
  3. Create 16 hash partitions ``tick_snapshots_p0..p15``.
  4. Create the PK + indexes on the parent (auto-propagate to children).
  5. ``INSERT INTO tick_snapshots SELECT * FROM tick_snapshots_legacy``
     (trivial at current data volume).
  6. Drop ``tick_snapshots_legacy``.

Revision ID: d7a8c5b91f24
Revises: c2d4e9a1f053
Create Date: 2026-05-21 18:30:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = "d7a8c5b91f24"
down_revision: Union[str, None] = "c2d4e9a1f053"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_N_PARTITIONS = 16


def upgrade() -> None:
    # 1. Park the existing rows out of the way.
    op.execute("ALTER TABLE tick_snapshots RENAME TO tick_snapshots_legacy")
    # The legacy FK + indexes ride along with the rename; we recreate them
    # by name on the new table so the post-migration shape matches the
    # pre-migration shape (just partitioned).
    op.execute("ALTER INDEX tick_snapshots_pkey RENAME TO tick_snapshots_legacy_pkey")
    op.execute(
        "ALTER INDEX ix_tick_snapshots_match_tick "
        "RENAME TO tick_snapshots_legacy_match_tick_idx"
    )
    op.execute(
        "ALTER INDEX ix_tick_snapshots_match_steam "
        "RENAME TO tick_snapshots_legacy_match_steam_idx"
    )

    # 2. New partitioned table — same columns, same PK shape, same FK target.
    op.execute(
        """
        CREATE TABLE tick_snapshots (
            match_id BIGINT NOT NULL,
            tick     INTEGER NOT NULL,
            steam_id BIGINT  NOT NULL,
            x        DOUBLE PRECISION NOT NULL,
            y        DOUBLE PRECISION NOT NULL,
            z        DOUBLE PRECISION NOT NULL,
            yaw      DOUBLE PRECISION NOT NULL,
            pitch    DOUBLE PRECISION NOT NULL,
            is_alive BOOLEAN NOT NULL DEFAULT TRUE,
            PRIMARY KEY (match_id, tick, steam_id),
            CONSTRAINT tick_snapshots_match_id_fkey
                FOREIGN KEY (match_id)
                REFERENCES matches(steam_match_id)
                ON DELETE CASCADE
        ) PARTITION BY HASH (match_id)
        """
    )

    # 3. 16 hash partitions.
    for i in range(_N_PARTITIONS):
        op.execute(
            f"CREATE TABLE tick_snapshots_p{i} PARTITION OF tick_snapshots "
            f"FOR VALUES WITH (MODULUS {_N_PARTITIONS}, REMAINDER {i})"
        )

    # 4. Secondary indexes on the parent — PG auto-creates a matching local
    #    index on every existing and future partition.
    op.execute(
        "CREATE INDEX ix_tick_snapshots_match_tick "
        "ON tick_snapshots (match_id, tick)"
    )
    op.execute(
        "CREATE INDEX ix_tick_snapshots_match_steam "
        "ON tick_snapshots (match_id, steam_id)"
    )

    # 5. Copy. Cheap at current volume; would be a freeze if we waited.
    op.execute("INSERT INTO tick_snapshots SELECT * FROM tick_snapshots_legacy")

    # 6. Tear down the placeholder.
    op.execute("DROP TABLE tick_snapshots_legacy")


def downgrade() -> None:
    # Inverse: collapse partitions back into a flat heap. Copy first so we
    # don't lose data when the partitioned parent goes away.
    op.execute("ALTER TABLE tick_snapshots RENAME TO tick_snapshots_partitioned")
    op.execute("ALTER INDEX tick_snapshots_pkey RENAME TO tick_snapshots_partitioned_pkey")
    op.execute(
        "ALTER INDEX ix_tick_snapshots_match_tick "
        "RENAME TO tick_snapshots_partitioned_match_tick_idx"
    )
    op.execute(
        "ALTER INDEX ix_tick_snapshots_match_steam "
        "RENAME TO tick_snapshots_partitioned_match_steam_idx"
    )
    op.execute(
        """
        CREATE TABLE tick_snapshots (
            match_id BIGINT NOT NULL,
            tick     INTEGER NOT NULL,
            steam_id BIGINT  NOT NULL,
            x        DOUBLE PRECISION NOT NULL,
            y        DOUBLE PRECISION NOT NULL,
            z        DOUBLE PRECISION NOT NULL,
            yaw      DOUBLE PRECISION NOT NULL,
            pitch    DOUBLE PRECISION NOT NULL,
            is_alive BOOLEAN NOT NULL DEFAULT TRUE,
            PRIMARY KEY (match_id, tick, steam_id),
            CONSTRAINT tick_snapshots_match_id_fkey
                FOREIGN KEY (match_id)
                REFERENCES matches(steam_match_id)
                ON DELETE CASCADE
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_tick_snapshots_match_tick ON tick_snapshots (match_id, tick)"
    )
    op.execute(
        "CREATE INDEX ix_tick_snapshots_match_steam ON tick_snapshots (match_id, steam_id)"
    )
    op.execute("INSERT INTO tick_snapshots SELECT * FROM tick_snapshots_partitioned")
    op.execute("DROP TABLE tick_snapshots_partitioned")
