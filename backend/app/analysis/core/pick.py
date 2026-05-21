"""Awpy column resolution with schema-drift fallbacks."""

from __future__ import annotations

from typing import Any

from app.analysis.core.awpy import DAMAGE_VARIANTS


def pick_col(df: Any, *names: str) -> str | None:
    """First column in ``names`` that exists on ``df``, or ``None``."""
    for n in names:
        if n in df.columns:
            return n
    return None


def pick_dmg_col(df: Any) -> str | None:
    """First awpy damage column present on ``df``, preferring HP-clamped."""
    return pick_col(df, *DAMAGE_VARIANTS)


__all__ = ["pick_col", "pick_dmg_col"]
