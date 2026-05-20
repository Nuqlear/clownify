"""Per-round metadata."""

from __future__ import annotations

from sqlalchemy import BigInteger, Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Round(Base):
    __tablename__ = "rounds"

    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), primary_key=True
    )
    round_number: Mapped[int] = mapped_column(Integer, primary_key=True)

    outcome: Mapped[str | None] = mapped_column(String(16), nullable=True)  # "T_win"/"CT_win"
    win_type: Mapped[str | None] = mapped_column(String(16), nullable=True)  # bomb/time/elim/defuse
    winner_side: Mapped[str | None] = mapped_column(String(4), nullable=True)  # "T"/"CT"
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    opening_kill_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    round_winning_kill_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mvp_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    bomb_plant_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bomb_plant_position: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    defuse_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    defuse_time_remaining_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)

    damage_t: Mapped[int | None] = mapped_column(Integer, nullable=True)
    damage_ct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    equipment_value_t: Mapped[int | None] = mapped_column(Integer, nullable=True)
    equipment_value_ct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    util_used_t: Mapped[int | None] = mapped_column(Integer, nullable=True)
    util_used_ct: Mapped[int | None] = mapped_column(Integer, nullable=True)
