"""``ParsedDemo`` dataclass + the awpy extra-player-props list.

``ParsedDemo`` is the typed intermediate representation every downstream
stage (rounds, stats, highlights, persistence) consumes. awpy quirks are
absorbed inside ``parsing/`` so consumers never see them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.analysis.core.awpy import AwpyColumn

# Extra player-level properties to extract from the per-tick state. These
# unlock per-buy-state K/D, money tracking, armor-aware metrics, plus the
# yaw/is_alive columns the replay needs. Names match demoparser2's
# property catalog.
EXTRA_PLAYER_PROPS: list[str] = [
    AwpyColumn.CURRENT_EQUIP_VALUE.value,
    AwpyColumn.ROUND_START_EQUIP_VALUE.value,
    AwpyColumn.BALANCE.value,
    AwpyColumn.ARMOR_VALUE.value,
    AwpyColumn.YAW.value,
    AwpyColumn.PITCH.value,
    AwpyColumn.IS_ALIVE.value,
    # Per-tick defuse-kit ownership — source for "rounds with a kit" + No Kit
    # badge. We read whether the kit is *held* during live play rather than
    # counting item_purchase events, which over-count refund/rebuy churn.
    AwpyColumn.HAS_DEFUSER.value,
]


@dataclass
class ParsedDemo:
    """awpy output after normalisation.

    Each attribute is a Polars DataFrame (or ``None`` when awpy didn't
    surface that table for the demo). Use ``.is_empty()`` to test for
    empty tables after parsing.
    """

    kills: Any = None
    damages: Any = None
    grenades: Any = None  # deduped + normalised — one row per throw
    smokes: Any = None
    infernos: Any = None
    flashes: Any = None  # populated from player_blind via demoparser2
    shots: Any = None
    weapon_fire: Any = None  # demoparser2 weapon_fire events — throw-count source
    footsteps: Any = None
    rounds: Any = None
    ticks: Any = None  # carries current_equip_value / round_start_equip_value / balance / armor
    bomb: Any = None
    # demoparser2 ``item_purchase`` events — paired with item_pickups for the
    # Sugar Daddy badge (weapons dropped to teammates). Columns: tick,
    # user_steamid, item.
    item_purchases: Any = None
    # demoparser2 ``item_pickup`` events filtered to non-throwables — source
    # for the Sugar Daddy badge (count of weapons dropped to teammates).
    # Columns: tick, user_steamid, item.
    item_pickups: Any = None
    header: dict[str, Any] = field(default_factory=dict)


__all__ = ["EXTRA_PLAYER_PROPS", "ParsedDemo"]
