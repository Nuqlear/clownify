"""DEPRECATED — re-export shim. Import from ``app.analysis.core.side`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.core.side import (
    HALFTIME_AFTER_ROUND,
    OT_HALF_LENGTH,
    Side,
    is_round_flipped,
    is_round_flipped_sql,
    parse_side,
    player_side_in_round,
    player_side_in_round_sql,
)

__all__ = [
    "HALFTIME_AFTER_ROUND",
    "OT_HALF_LENGTH",
    "Side",
    "is_round_flipped",
    "is_round_flipped_sql",
    "parse_side",
    "player_side_in_round",
    "player_side_in_round_sql",
]
