"""Grenade normalisation for awpy's per-tick projectile rows.

awpy's raw ``grenades`` table has one row per ACTIVE TICK per grenade
(1.5M rows for a real match). We dedupe to one row per throw and
normalise the awpy class names (``CFlashbangProjectile``) to lowercase
``GrenadeType`` slugs.
"""

from __future__ import annotations

from typing import Any

from app.analysis.core.awpy import AwpyColumn
from app.analysis.core.classify import classify_grenade


def _normalise_grenade_type(raw: str) -> str:
    """Map awpy's class-style names to clean lowercase types.

    Falls back to the first 32 chars of the raw value if no substring
    matches — keeps unknown awpy class names visible without panic.
    """
    gt = classify_grenade(raw)
    if gt is not None:
        return gt.value
    return raw[:32] if isinstance(raw, str) else "unknown"


def normalise_grenades(df: Any) -> Any:
    """Collapse awpy's per-tick grenade rows into one row per throw, with
    the full in-flight trajectory + landing position attached.

    Strategy:
      1. Filter to ``*Projectile`` rows (the in-flight phase). Non-projectile
         rows are per-tick samples of the grenade in a player's inventory
         and inflate the table to ~1.5M rows.
      2. Group by (round_num, entity_id) — each entity_id is one specific
         grenade instance within a round.
      3. Per group: earliest tick = throw, latest tick = landing, full
         (tick, x, y, z) sequence = trajectory.
      4. Normalise ``grenade_type`` from awpy's class names to short
         lowercase tokens.

    Brings ~1.5M rows down to ~700 for a normal match.
    """
    if df is None:
        return None
    gtype = AwpyColumn.GRENADE_TYPE.value
    eid = AwpyColumn.ENTITY_ID.value
    tick = AwpyColumn.TICK.value
    rn = AwpyColumn.ROUND_NUM.value
    thrower = AwpyColumn.THROWER_STEAMID.value
    if gtype not in df.columns or eid not in df.columns:
        return df

    import polars as pl

    df = df.filter(df[gtype].str.contains("Projectile"))
    if df.is_empty():
        return None

    df = df.sort(tick)
    df = df.group_by([rn, eid]).agg(
        [
            pl.col(tick).first().alias(tick),
            pl.col(tick).last().alias("tick_land"),
            pl.col(gtype).first(),
            pl.col(thrower).first(),
            pl.col("X").first().alias("throw_x"),
            pl.col("Y").first().alias("throw_y"),
            pl.col("Z").first().alias("throw_z"),
            pl.col("X").last().alias("land_x"),
            pl.col("Y").last().alias("land_y"),
            pl.col("Z").last().alias("land_z"),
            pl.struct([tick, "X", "Y", "Z"]).alias("trajectory"),
        ]
    )
    df = df.with_columns(
        pl.col(gtype).map_elements(_normalise_grenade_type, return_dtype=pl.Utf8)
    )
    # Forward-compat aliases that downstream code already reads.
    df = df.rename({"throw_x": "X", "throw_y": "Y", "throw_z": "Z"})
    return df


__all__ = ["normalise_grenades"]
