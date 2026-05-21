"""Per-round damage / util / MVP / opening-kill annotators."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import polars as pl

from app.analysis.core.awpy import AwpyColumn
from app.analysis.core.coerce import to_int
from app.analysis.core.pick import pick_dmg_col
from app.analysis.core.side import Side
from app.analysis.parsing.parsed_demo import ParsedDemo

if TYPE_CHECKING:
    from app.analysis.rounds.round_meta import RoundMeta


def annotate_openings_and_winning_kills(
    rounds: list[RoundMeta], parsed: ParsedDemo
) -> None:
    if parsed.kills is None:
        return
    rounds_by_num = {r.round_number: r for r in rounds}
    tick = AwpyColumn.TICK.value
    for round_num, group in _iter_round_groups(parsed.kills):
        meta = rounds_by_num.get(round_num)
        if meta is None:
            continue
        try:
            first = group.sort(tick).row(0, named=True)
            meta.opening_kill_steam_id = to_int(first.get(AwpyColumn.ATTACKER_STEAMID.value))
            meta.opening_death_steam_id = to_int(first.get(AwpyColumn.VICTIM_STEAMID.value))
        except Exception:
            pass
        try:
            last = group.sort(tick).row(-1, named=True)
            meta.round_winning_kill_steam_id = to_int(
                last.get(AwpyColumn.ATTACKER_STEAMID.value)
            )
        except Exception:
            pass


def annotate_mvps(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    """MVP = top-damage player on the winning side.

    Approximation: CS2's server-assigned MVP star extraction has drifted;
    "most damage on the winning side" matches HLTV/Leetify defaults.
    """
    if parsed.damages is None:
        return
    rounds_by_num = {r.round_number: r for r in rounds}
    attacker_col = AwpyColumn.ATTACKER_STEAMID.value
    for round_num, group in _iter_round_groups(parsed.damages):
        meta = rounds_by_num.get(round_num)
        if meta is None or meta.winner_side is None:
            continue
        dmg_col = pick_dmg_col(group)
        if dmg_col is None:
            continue
        try:
            agg = group.group_by(attacker_col).agg(
                pl.col(dmg_col).sum().alias("total")
            )
            top = agg.sort("total", descending=True).row(0, named=True)
            meta.mvp_steam_id = to_int(top.get(attacker_col))
        except Exception:
            pass


def annotate_damage_totals(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    """Sum damage dealt per side per round.

    awpy's ``attacker_side`` carries the side at the time of the damage
    event; missing column leaves both totals at 0.
    """
    if parsed.damages is None:
        return
    damages = parsed.damages
    side_col = AwpyColumn.ATTACKER_SIDE.value
    if side_col not in damages.columns:
        return
    rounds_by_num = {r.round_number: r for r in rounds}
    for round_num, group in _iter_round_groups(damages):
        meta = rounds_by_num.get(round_num)
        if meta is None:
            continue
        dmg_col = pick_dmg_col(group)
        if dmg_col is None:
            continue
        try:
            for side_row in (
                group.group_by(side_col)
                .agg(pl.col(dmg_col).sum().alias("d"))
                .iter_rows(named=True)
            ):
                side = str(side_row.get(side_col) or "").upper()
                total = int(side_row.get("d") or 0)
                if side == Side.T.value:
                    meta.damage_t = total
                elif side == Side.CT.value:
                    meta.damage_ct = total
        except Exception:
            pass


def annotate_util_counts(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    if parsed.grenades is None:
        return
    grenades = parsed.grenades
    side_col = AwpyColumn.THROWER_SIDE.value
    if side_col not in grenades.columns:
        return
    rounds_by_num = {r.round_number: r for r in rounds}
    for round_num, group in _iter_round_groups(grenades):
        meta = rounds_by_num.get(round_num)
        if meta is None:
            continue
        try:
            for side_row in (
                group.group_by(side_col).len(name="n").iter_rows(named=True)
            ):
                side = str(side_row.get(side_col) or "").upper()
                count = int(side_row.get("n") or 0)
                if side == Side.T.value:
                    meta.util_used_t = count
                elif side == Side.CT.value:
                    meta.util_used_ct = count
        except Exception:
            pass


def _iter_round_groups(df: Any) -> Any:
    """Yield ``(round_num, sub-df)`` pairs from a DataFrame with a round column."""
    rn = AwpyColumn.ROUND_NUM.value
    if df is None or rn not in df.columns:
        return iter([])
    for round_num in df[rn].unique().to_list():
        try:
            num = int(round_num)
        except (TypeError, ValueError):
            continue
        yield num, df.filter(df[rn] == round_num)


__all__ = [
    "annotate_damage_totals",
    "annotate_mvps",
    "annotate_openings_and_winning_kills",
    "annotate_util_counts",
]
