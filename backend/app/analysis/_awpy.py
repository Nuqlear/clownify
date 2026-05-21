"""Shared helpers for reading awpy / polars DataFrames.

awpy emits polars DataFrames whose schema drifts between versions:
columns get renamed, types become looser, and the ``damage`` column has
two variants (HP-clamped vs raw weapon damage). These helpers absorb the
drift in one place so analysis / persistence / detector code doesn't
reinvent the same defensive coercion.

Originally each module had its own ``_int`` / ``_pick`` / ``_truthy`` —
14+ copies that were drifting independently. New code should import
from here.
"""

from __future__ import annotations

from typing import Any


def to_int(value: Any) -> int | None:
    """Coerce to ``int`` or return ``None`` for missing / non-numeric input."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def to_str(value: Any) -> str | None:
    """Coerce to ``str`` or ``None``. Empty strings normalise to ``None``."""
    if value is None:
        return None
    s = str(value)
    return s if s else None


def pick_col(df: Any, *names: str) -> str | None:
    """First column in ``names`` that exists on ``df``, or ``None``.

    Standard awpy-drift accommodation: code that wants ``"dmg_health_real"``
    falls back to ``"dmg_health"`` falls back to ``"damage"`` and so on.
    """
    for n in names:
        if n in df.columns:
            return n
    return None


# Preferred order for damage columns:
#   dmg_health_real — HP-clamped (sums per round bounded by 100 per victim,
#                     matches HLTV / scoreboard semantics)
#   dmg_health      — raw weapon damage; AWP HS overshoots by ~4×
#   damage          — older awpy versions
#   hp_damage       — older awpy versions
_DAMAGE_COL_PREFERENCE: tuple[str, ...] = (
    "dmg_health_real",
    "dmg_health",
    "damage",
    "hp_damage",
)


def pick_dmg_col(df: Any) -> str | None:
    """The first awpy damage column present on ``df``, preferring HP-clamped."""
    return pick_col(df, *_DAMAGE_COL_PREFERENCE)


def is_truthy(row: dict[str, Any], *names: str) -> bool:
    """True iff any of the ``names`` keys has a truthy value (``True`` or ``1``).

    awpy boolean columns sometimes arrive as 0/1 ints from demoparser2 and
    sometimes as bools. ``bool(value)`` would over-accept (e.g. strings);
    this is the exact-match form to avoid that.
    """
    for n in names:
        v = row.get(n)
        if v is True or v == 1:
            return True
    return False


def xyz_from(x: Any, y: Any, z: Any) -> dict[str, float] | None:
    """Build a ``{"x", "y", "z"}`` dict from three scalars, or ``None``."""
    if x is None or y is None or z is None:
        return None
    try:
        return {"x": float(x), "y": float(y), "z": float(z)}
    except (TypeError, ValueError):
        return None


def xyz_from_row(
    row: dict[str, Any], *, prefix: str, flat: bool = False
) -> dict[str, float] | None:
    """Pull a 3-vector out of a row using a column-name prefix.

    awpy uses naming like ``attacker_X``, ``attacker_Y``, ``attacker_Z`` for
    positional fields; pass ``prefix="attacker_"``. The ``flat=True`` form
    is for cases like the smoke center where columns are just X / Y / Z.
    """
    if flat:
        x = row.get("X") or row.get("x")
        y = row.get("Y") or row.get("y")
        z = row.get("Z") or row.get("z")
    else:
        x = row.get(f"{prefix}X")
        y = row.get(f"{prefix}Y")
        z = row.get(f"{prefix}Z")
        if x is None:
            x = row.get(f"{prefix}x")
            y = row.get(f"{prefix}y")
            z = row.get(f"{prefix}z")
    return xyz_from(x, y, z)


__all__ = [
    "is_truthy",
    "pick_col",
    "pick_dmg_col",
    "to_float",
    "to_int",
    "to_str",
    "xyz_from",
    "xyz_from_row",
]
