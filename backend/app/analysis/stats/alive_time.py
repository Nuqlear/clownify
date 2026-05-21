"""Compute per-player alive time across the match.

For each round, each player's alive time is::

    (death_tick if died, else round_end_tick) - round_start_tick

Summed across rounds and converted to seconds. Source for the
**Ancient One** badge.

Read directly from ``parsed.rounds`` (awpy's per-round window data) +
``parsed.kills`` (death ticks). No new persisted column on rounds is
needed — the window comes back out of awpy on every re-parse.
"""

from __future__ import annotations

from collections import defaultdict

from app.analysis.core.awpy import (
    ROUND_END_TICK_VARIANTS,
    ROUND_NUM_VARIANTS,
    ROUND_START_TICK_VARIANTS,
)
from app.analysis.core.coerce import to_int
from app.analysis.core.pick import pick_col
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.stats.player_stats import PlayerStats
from app.analysis.stats.base import ComputeContext, StatComputer


def compute_alive_time(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
) -> None:
    """Populate ``PlayerStats.seconds_alive`` for each player.

    Silent no-op when awpy didn't surface round windows (missing
    start/end_tick columns) — same defensive pattern as ``compute_economy``.
    """
    if parsed.rounds is None or parsed.kills is None:
        return

    rounds_df = parsed.rounds
    start_col = pick_col(rounds_df, *ROUND_START_TICK_VARIANTS)
    end_col = pick_col(rounds_df, *ROUND_END_TICK_VARIANTS)
    round_col = pick_col(rounds_df, *ROUND_NUM_VARIANTS)
    if start_col is None or end_col is None or round_col is None:
        return

    # (round_num) -> (start_tick, end_tick)
    round_windows: dict[int, tuple[int, int]] = {}
    for row in rounds_df.iter_rows(named=True):
        rn = to_int(row.get(round_col))
        s = to_int(row.get(start_col))
        e = to_int(row.get(end_col))
        if rn is None or s is None or e is None:
            continue
        round_windows[rn] = (s, e)

    # Earliest death tick per (round, player). A player can only die once
    # per round in CS, but defensive min() in case of duplicate rows.
    death_tick: dict[tuple[int, int], int] = {}
    # Track everyone who appears in the round (attacker OR victim) so we can
    # count survivors too — they earn full round duration of alive time.
    appeared: dict[int, set[int]] = defaultdict(set)
    for row in parsed.kills.iter_rows(named=True):
        rn = to_int(row.get("round_num"))
        attacker = to_int(row.get("attacker_steamid"))
        victim = to_int(row.get("victim_steamid"))
        tick = to_int(row.get("tick"))
        if rn is None:
            continue
        if attacker is not None:
            appeared[rn].add(attacker)
        if victim is not None:
            appeared[rn].add(victim)
            if tick is not None:
                key = (rn, victim)
                if key not in death_tick or tick < death_tick[key]:
                    death_tick[key] = tick

    alive_ticks: dict[int, int] = defaultdict(int)
    for rn, players in appeared.items():
        win = round_windows.get(rn)
        if win is None:
            continue
        start, end = win
        if end <= start:
            continue
        for sid in players:
            death = death_tick.get((rn, sid))
            stop = death if (death is not None and death < end) else end
            ticks = max(0, stop - start)
            alive_ticks[sid] += ticks

    for sid, ticks in alive_ticks.items():
        rec = stats.get(sid)
        if rec is None:
            rec = PlayerStats(steam_id=sid)
            stats[sid] = rec
        rec.seconds_alive += ticks // 64


__all__ = ["AliveTimeComputer", "compute_alive_time"]


class AliveTimeComputer(StatComputer):
    name = "alive_time"

    def compute(self, ctx: ComputeContext) -> None:
        compute_alive_time(ctx.parsed, ctx.stats.as_dict())
