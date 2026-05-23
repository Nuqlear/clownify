"""Event tables persisted directly from the awpy parse output.

Each table is keyed by an integer PK and references its parent match. Indexes
on (match_id, round_number) accelerate the dominant access pattern: "show me
all kills/grenades/etc. for this round of this match."
"""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Kill(Base):
    __tablename__ = "kills"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    tick: Mapped[int] = mapped_column(Integer, nullable=False)

    killer_steam_id: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )  # null = environment / suicide
    victim_steam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    assister_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    flash_assister_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    weapon: Mapped[str | None] = mapped_column(String(32), nullable=True)
    headshot: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    wallbang: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    through_smoke: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    no_scope: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    distance: Mapped[float | None] = mapped_column(Float, nullable=True)

    killer_position: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    victim_position: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


Index("ix_kills_match_round", Kill.match_id, Kill.round_number)


class Damage(Base):
    __tablename__ = "damages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    tick: Mapped[int] = mapped_column(Integer, nullable=False)

    attacker_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    victim_steam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    weapon: Mapped[str | None] = mapped_column(String(32), nullable=True)
    damage: Mapped[int] = mapped_column(Integer, nullable=False)
    armor_damage: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    hitgroup: Mapped[str | None] = mapped_column(String(32), nullable=True)


Index("ix_damages_match_round", Damage.match_id, Damage.round_number)


class Grenade(Base):
    __tablename__ = "grenades"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    tick_throw: Mapped[int] = mapped_column(Integer, nullable=False)

    thrower_steam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    grenade_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # smoke/flash/he/molotov/incendiary/decoy

    # awpy's per-projectile entity index. Stable within ``(match_id, round_number)``
    # so smokes/infernos/flashes carry the same entity_id and can be linked
    # back to the originating grenade via a single index lookup.
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    throw_position: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    throw_velocity: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Array of {"tick": int, "x": float, "y": float, "z": float}
    trajectory: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    land_position: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


Index("ix_grenades_match_round", Grenade.match_id, Grenade.round_number)
Index(
    "ix_grenades_match_round_entity",
    Grenade.match_id,
    Grenade.round_number,
    Grenade.entity_id,
)


class Smoke(Base):
    __tablename__ = "smokes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)

    grenade_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("grenades.id", ondelete="SET NULL"), nullable=True
    )
    # See ``Grenade.entity_id``. Lets the match-detail read path link a smoke
    # back to its grenade via ``(match_id, round_number, entity_id)``.
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thrower_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tick_deployed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tick_expired: Mapped[int | None] = mapped_column(Integer, nullable=True)
    center: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


Index("ix_smokes_match_round", Smoke.match_id, Smoke.round_number)


class Inferno(Base):
    __tablename__ = "infernos"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)

    grenade_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("grenades.id", ondelete="SET NULL"), nullable=True
    )
    # See ``Grenade.entity_id``.
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thrower_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tick_started: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tick_ended: Mapped[int | None] = mapped_column(Integer, nullable=True)
    area: Mapped[list | None] = mapped_column(JSONB, nullable=True)


Index("ix_infernos_match_round", Inferno.match_id, Inferno.round_number)


class Flash(Base):
    __tablename__ = "flashes"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)

    grenade_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("grenades.id", ondelete="SET NULL"), nullable=True
    )
    # See ``Grenade.entity_id``. For flashes this is correlated at parse time
    # (the underlying ``player_blind`` event has no projectile reference) by
    # nearest detonation tick within the flash attribution window.
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thrower_steam_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tick_detonated: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Array of {"steam_id": int, "blind_duration_seconds": float, "is_teammate": bool}
    affected_players: Mapped[list | None] = mapped_column(JSONB, nullable=True)


Index("ix_flashes_match_round", Flash.match_id, Flash.round_number)


class Shot(Base):
    __tablename__ = "shots"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    tick: Mapped[int] = mapped_column(Integer, nullable=False)

    shooter_steam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    weapon: Mapped[str | None] = mapped_column(String(32), nullable=True)
    origin: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    direction: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


Index("ix_shots_match_round", Shot.match_id, Shot.round_number)


class Footstep(Base):
    __tablename__ = "footsteps"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    match_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("matches.steam_match_id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    tick: Mapped[int] = mapped_column(Integer, nullable=False)

    player_steam_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    position: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


Index("ix_footsteps_match_round", Footstep.match_id, Footstep.round_number)
