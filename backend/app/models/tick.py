"""Downsampled tick snapshots.

At 64 tickrate we store every 8th tick → 8 Hz position and view-angle snapshots
per player. The composite index on (match_id, tick, steam_id) covers the
dominant query: "give me everyone's position at tick X in this match."
"""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, Index, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class TickSnapshot(Base):
    __tablename__ = "tick_snapshots"
    # HASH-partitioned on ``match_id`` into 16 partitions. The PK includes
    # match_id so it propagates as a local index on each partition. Single-
    # match reads (``WHERE match_id = X``) prune to one partition; vacuum
    # runs per partition and stays bounded as the corpus grows.
    __table_args__ = {"postgresql_partition_by": "HASH (match_id)"}

    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), primary_key=True
    )
    tick: Mapped[int] = mapped_column(Integer, primary_key=True)
    steam_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    x: Mapped[float] = mapped_column(Float, nullable=False)
    y: Mapped[float] = mapped_column(Float, nullable=False)
    z: Mapped[float] = mapped_column(Float, nullable=False)
    yaw: Mapped[float] = mapped_column(Float, nullable=False)
    pitch: Mapped[float] = mapped_column(Float, nullable=False)
    # Defaults to True for back-compat with rows written before the parser
    # started extracting ``is_alive``. Once a match is re-parsed the column
    # carries the real per-tick alive flag.
    is_alive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


Index("ix_tick_snapshots_match_tick", TickSnapshot.match_id, TickSnapshot.tick)
Index("ix_tick_snapshots_match_steam", TickSnapshot.match_id, TickSnapshot.steam_id)
