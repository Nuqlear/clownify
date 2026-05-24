"""Defuse-kit ownership per round — source for the No Kit badge + record.

We measure whether a player *held* a defuse kit during live play, not how
many times they clicked "buy". Counting ``item_purchase`` events over-counts
badly: a single net kit can fire several purchase rows (refund → rebuy churn
during freeze/buytime), and the raw count routinely exceeds the number of CT
rounds a player even played. Ownership sidesteps all of it.

Method, per (round, player):

  1. Take ``has_defuser`` over every LIVE tick of the round — ticks in
     ``[start_tick, end_tick]`` where ``start_tick`` is freeze-end (round
     goes live; see ``RoundMeta``). Restricting to ≥ freeze-end discards the
     freeze-time buy/refund churn: a kit bought-then-refunded reads False
     from freeze-end on.
  2. ``max(has_defuser)`` across that window — True iff the player possessed
     a kit at any point once the round was live. This also catches a kit
     bought a few seconds into the round (buytime extends past freeze) and a
     kit picked up off a dead teammate.

``defuse_kit_rounds`` is the count of rounds that resolve True. Only CT can
hold a defuser, so this is implicitly "CT rounds entered/played with a kit"
— no side filter needed. Silent no-op when ticks or the column are absent
(older demos / awpy schema drift); we don't fabricate data.
"""

from __future__ import annotations

from app.analysis.core.awpy import STEAMID_TICK_VARIANTS, AwpyColumn
from app.analysis.core.coerce import to_int
from app.analysis.core.pick import pick_col
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.round_meta import RoundMeta
from app.analysis.stats.base import ComputeContext, StatComputer, get_or_create
from app.analysis.stats.player_stats import PlayerStats


def compute_kit_ownership(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    *,
    rounds: list[RoundMeta],
) -> None:
    """Populate ``PlayerStats.defuse_kit_rounds`` from per-tick has_defuser."""
    if parsed.ticks is None:
        return
    ticks = parsed.ticks
    has_col = pick_col(ticks, AwpyColumn.HAS_DEFUSER.value)
    round_col = pick_col(ticks, AwpyColumn.ROUND_NUM.value, "round")
    tick_col = pick_col(ticks, AwpyColumn.TICK.value)
    steam_col = pick_col(ticks, *STEAMID_TICK_VARIANTS)
    if has_col is None or round_col is None or tick_col is None or steam_col is None:
        return

    windows = [
        (r.round_number, r.start_tick, r.end_tick)
        for r in rounds
        if r.start_tick is not None and r.end_tick is not None
    ]
    if not windows:
        return

    import polars as pl

    win_df = pl.DataFrame(
        {
            round_col: [w[0] for w in windows],
            "_win_start": [w[1] for w in windows],
            "_win_end": [w[2] for w in windows],
        }
    )
    owned = (
        ticks.select([round_col, tick_col, steam_col, has_col])
        .join(win_df, on=round_col, how="inner")
        .filter(
            (pl.col(tick_col) >= pl.col("_win_start")) & (pl.col(tick_col) <= pl.col("_win_end"))
        )
        .group_by([round_col, steam_col])
        .agg(pl.col(has_col).fill_null(False).max().alias("_had"))
        .filter(pl.col("_had"))
        .group_by(steam_col)
        .agg(pl.len().alias("_kit_rounds"))
    )

    for row in owned.iter_rows(named=True):
        sid = to_int(row.get(steam_col))
        n = to_int(row.get("_kit_rounds"))
        if sid is None or n is None:
            continue
        get_or_create(stats, sid).defuse_kit_rounds += n


__all__ = ["KitOwnershipComputer", "compute_kit_ownership"]


class KitOwnershipComputer(StatComputer):
    name = "kit_ownership"

    def compute(self, ctx: ComputeContext) -> None:
        compute_kit_ownership(ctx.parsed, ctx.stats.as_dict(), rounds=ctx.rounds)
