"""awpy / demoparser2 vocabulary.

This module is the single source of truth for column / frame / event
names emitted by awpy. Every analysis module that reads a polars
DataFrame or names an event stream goes through ``AwpyColumn``,
``AwpyFrame``, or ``AwpyEvent`` instead of hardcoding the strings.

When awpy renames a column between versions this is the one file that
changes. Variant tuples (``DAMAGE_VARIANTS``, ``ROUND_NUM_VARIANTS``, …)
codify the schema-drift fallback chains and are consumed via
``core.pick.pick_col``.
"""

from __future__ import annotations

from enum import StrEnum


class AwpyColumn(StrEnum):
    """Polars column names awpy / demoparser2 emit on event DataFrames."""

    ATTACKER_STEAMID = "attacker_steamid"
    VICTIM_STEAMID = "victim_steamid"
    ASSISTER_STEAMID = "assister_steamid"
    FLASH_ASSISTER_STEAMID = "flash_assister_steamid"
    USER_STEAMID = "user_steamid"
    PLAYER_STEAMID = "player_steamid"
    STEAMID = "steamid"
    THROWER_STEAMID = "thrower_steamid"
    FLASHED_STEAMID = "flashed_steamid"

    TICK = "tick"
    ROUND_NUM = "round_num"
    ROUND_NUMBER = "round_number"
    START_TICK = "start_tick"
    END_TICK = "end_tick"
    OFFICIAL_END = "official_end"
    FREEZE_END = "freeze_end"

    DMG_HEALTH_REAL = "dmg_health_real"
    DMG_HEALTH = "dmg_health"
    DMG_ARMOR = "dmg_armor"
    HITGROUP = "hitgroup"

    HEADSHOT = "headshot"
    PENETRATED = "penetrated"
    NOSCOPE = "noscope"
    THRUSMOKE = "thrusmoke"
    ASSISTEDFLASH = "assistedflash"
    DISTANCE = "distance"

    ATTACKER_SIDE = "attacker_side"
    VICTIM_SIDE = "victim_side"
    THROWER_SIDE = "thrower_side"
    WEAPON = "weapon"
    BLIND_DURATION = "blind_duration"
    EVENT = "event"

    ROUND_START_EQUIP_VALUE = "round_start_equip_value"
    CURRENT_EQUIP_VALUE = "current_equip_value"
    EQUIP_VALUE = "equip_value"
    EQUIPMENT_VALUE = "equipment_value"
    BALANCE = "balance"
    ARMOR_VALUE = "armor_value"

    IS_ALIVE = "is_alive"
    HAS_DEFUSER = "has_defuser"
    YAW = "yaw"
    PITCH = "pitch"
    ITEM = "item"

    GRENADE_TYPE = "grenade_type"
    ENTITY_ID = "entity_id"


class AwpyFrame(StrEnum):
    """Attribute names on ``awpy.Demo`` (and our ``ParsedDemo``)."""

    KILLS = "kills"
    DAMAGES = "damages"
    GRENADES = "grenades"
    SMOKES = "smokes"
    INFERNOS = "infernos"
    FLASHES = "flashes"
    SHOTS = "shots"
    FOOTSTEPS = "footsteps"
    ROUNDS = "rounds"
    TICKS = "ticks"
    BOMB = "bomb"


class AwpyEvent(StrEnum):
    """Event names accepted by ``demoparser2.parse_events([...])``."""

    PLAYER_BLIND = "player_blind"
    ITEM_PURCHASE = "item_purchase"
    ITEM_PICKUP = "item_pickup"
    WEAPON_FIRE = "weapon_fire"


# Preferred order for damage columns:
#   dmg_health_real — HP-clamped; matches HLTV / scoreboard semantics.
#   dmg_health      — raw weapon damage; AWP HS overshoots by ~4x.
#   damage, hp_damage — older awpy versions.
DAMAGE_VARIANTS: tuple[str, ...] = (
    AwpyColumn.DMG_HEALTH_REAL.value,
    AwpyColumn.DMG_HEALTH.value,
    "damage",
    "hp_damage",
)
ROUND_NUM_VARIANTS: tuple[str, ...] = (
    AwpyColumn.ROUND_NUM.value,
    AwpyColumn.ROUND_NUMBER.value,
)
ROUND_START_TICK_VARIANTS: tuple[str, ...] = (
    AwpyColumn.START_TICK.value,
    AwpyColumn.FREEZE_END.value,
    "start",
)
ROUND_END_TICK_VARIANTS: tuple[str, ...] = (
    AwpyColumn.END_TICK.value,
    AwpyColumn.OFFICIAL_END.value,
    "end",
)
EQUIP_STATE_VARIANTS: tuple[str, ...] = (
    AwpyColumn.ROUND_START_EQUIP_VALUE.value,
    AwpyColumn.CURRENT_EQUIP_VALUE.value,
    AwpyColumn.EQUIP_VALUE.value,
    AwpyColumn.EQUIPMENT_VALUE.value,
)
STEAMID_TICK_VARIANTS: tuple[str, ...] = (
    AwpyColumn.STEAMID.value,
    AwpyColumn.PLAYER_STEAMID.value,
)
PURCHASE_ITEM_VARIANTS: tuple[str, ...] = (
    AwpyColumn.ITEM.value,
    AwpyColumn.WEAPON.value,
    "item_name",
)
PURCHASE_USER_VARIANTS: tuple[str, ...] = (
    AwpyColumn.USER_STEAMID.value,
    AwpyColumn.STEAMID.value,
    AwpyColumn.PLAYER_STEAMID.value,
)


__all__ = [
    "DAMAGE_VARIANTS",
    "EQUIP_STATE_VARIANTS",
    "PURCHASE_ITEM_VARIANTS",
    "PURCHASE_USER_VARIANTS",
    "ROUND_END_TICK_VARIANTS",
    "ROUND_NUM_VARIANTS",
    "ROUND_START_TICK_VARIANTS",
    "STEAMID_TICK_VARIANTS",
    "AwpyColumn",
    "AwpyEvent",
    "AwpyFrame",
]
