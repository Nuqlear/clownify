"""Defensive coercion helpers for awpy / polars DataFrame rows.

awpy column types are loose: ints come back as 0/1 bools, scalars can be
None, and 3-vector positional fields use a mix of upper/lowercase column
suffixes between versions. These helpers absorb the drift in one place.
"""

from __future__ import annotations

from typing import Any


def to_int(value: Any) -> int | None:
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
    """Empty strings normalise to ``None``."""
    if value is None:
        return None
    s = str(value)
    return s if s else None


def is_truthy(row: dict[str, Any], *names: str) -> bool:
    """True iff any of the ``names`` keys has value ``True`` or ``1``.

    awpy boolean columns sometimes arrive as 0/1 ints from demoparser2 and
    sometimes as bools. ``bool(value)`` would over-accept strings; this is
    the exact-match form.
    """
    for n in names:
        v = row.get(n)
        if v is True or v == 1:
            return True
    return False


def xyz_from(x: Any, y: Any, z: Any) -> dict[str, float] | None:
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

    awpy uses naming like ``attacker_X``, ``attacker_Y``, ``attacker_Z``;
    pass ``prefix="attacker_"``. ``flat=True`` is for cases like the smoke
    center where columns are just X / Y / Z.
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
    "to_float",
    "to_int",
    "to_str",
    "xyz_from",
    "xyz_from_row",
]
