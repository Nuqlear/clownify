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
from typing import Any

from app.analysis.parser import ParsedDemo
from app.analysis.stats import PlayerStats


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
    start_col = _pick(rounds_df, "start_tick", "start")
    end_col = _pick(rounds_df, "end_tick", "official_end", "end")
    round_col = _pick(rounds_df, "round_num", "round_number")
    if start_col is None or end_col is None or round_col is None:
        return

    # (round_num) -> (start_tick, end_tick)
    round_windows: dict[int, tuple[int, int]] = {}
    for row in rounds_df.iter_rows(named=True):
        rn = _int(row.get(round_col))
        s = _int(row.get(start_col))
        e = _int(row.get(end_col))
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
        rn = _int(row.get("round_num"))
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        tick = _int(row.get("tick"))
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


def _pick(df: Any, *names: str) -> str | None:
    for n in names:
        if n in df.columns:
            return n
    return None


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


__all__ = ["compute_alive_time"]
