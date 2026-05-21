"""Bomb plant / defuse annotation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.analysis.core.awpy import AwpyColumn
from app.analysis.core.coerce import to_int
from app.analysis.core.values import BombEvent
from app.analysis.parsing.parsed_demo import ParsedDemo

if TYPE_CHECKING:
    from app.analysis.rounds.round_meta import RoundMeta


def annotate_bomb_events(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    """Extract bomb plant + defuse ticks from awpy's bomb event DataFrame.

    Defuse-time-remaining isn't in awpy 2.x — left at None until upstream
    surfaces it.
    """
    if parsed.bomb is None:
        return
    bomb = parsed.bomb
    if AwpyColumn.EVENT.value not in bomb.columns:
        return
    rounds_by_num = {r.round_number: r for r in rounds}

    for event_row in bomb.filter(
        bomb[AwpyColumn.EVENT.value] == BombEvent.PLANT.value
    ).iter_rows(named=True):
        meta = rounds_by_num.get(int(event_row.get(AwpyColumn.ROUND_NUM.value) or 0))
        if meta is None:
            continue
        meta.bomb_plant_tick = to_int(event_row.get(AwpyColumn.TICK.value))
        meta.bomb_plant_steam_id = to_int(
            event_row.get(AwpyColumn.USER_STEAMID.value)
            or event_row.get(AwpyColumn.STEAMID.value)
            or event_row.get(AwpyColumn.PLAYER_STEAMID.value)
        )
        x = event_row.get("X") or event_row.get("x")
        y = event_row.get("Y") or event_row.get("y")
        z = event_row.get("Z") or event_row.get("z")
        if all(v is not None for v in (x, y, z)):
            meta.bomb_plant_position = {"x": float(x), "y": float(y), "z": float(z)}

    for event_row in bomb.filter(
        bomb[AwpyColumn.EVENT.value] == BombEvent.DEFUSE.value
    ).iter_rows(named=True):
        meta = rounds_by_num.get(int(event_row.get(AwpyColumn.ROUND_NUM.value) or 0))
        if meta is None:
            continue
        meta.defuse_tick = to_int(event_row.get(AwpyColumn.TICK.value))
        meta.bomb_defuse_steam_id = to_int(
            event_row.get(AwpyColumn.USER_STEAMID.value)
            or event_row.get(AwpyColumn.STEAMID.value)
            or event_row.get(AwpyColumn.PLAYER_STEAMID.value)
        )


__all__ = ["annotate_bomb_events"]
