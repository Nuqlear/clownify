"""KAST rounds = per-round count of K/A/S/T participation.

For each round and each player on the 10-player roster we check:

  K — got at least one kill in the round
  A — got at least one assist in the round
  S — survived to round end (didn't appear as a victim)
  T — was traded within ``TRADE_WINDOW_SECONDS`` of their death (the trade
      detection lives in ``app.analysis.trades`` and we reuse its output)

A player has a "KASTed round" if any one of those is true. Plain percent
(``kast_rounds / num_rounds``) is exposed via ``PlayerStats.kast_percent``.

This module needs the team roster per round (built upstream from kills) so
we can iterate over all 10 player slots, not just players who happened to
make a kill — surviving without any kill/assist still counts.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.analysis.parser import ParsedDemo
from app.analysis.stats import PlayerStats
from app.analysis.trades import TradeEvent


def compute_kast(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    *,
    rosters: dict[int, dict[int, str]],
    trades: list[TradeEvent],
) -> None:
    """Increment ``kast_rounds`` for every (round, player) that K/A/S/Ted."""
    if parsed.kills is None:
        return

    # Pre-bucket trades by (round, victim) for fast lookup.
    traded: set[tuple[int, int]] = {(t.round_num, t.victim) for t in trades}

    # Aggregate per-round K/A/death sets from kills.
    kills_by_round: dict[int, set[int]] = defaultdict(set)
    assists_by_round: dict[int, set[int]] = defaultdict(set)
    deaths_by_round: dict[int, set[int]] = defaultdict(set)

    for row in parsed.kills.iter_rows(named=True):
        round_num = _int(row.get("round_num"))
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        assister = _int(row.get("assister_steamid"))
        if round_num is None:
            continue
        if attacker is not None and attacker != victim:
            kills_by_round[round_num].add(attacker)
        if assister is not None and assister != attacker:
            assists_by_round[round_num].add(assister)
        if victim is not None:
            deaths_by_round[round_num].add(victim)

    for round_num, roster in rosters.items():
        for steam_id in roster:
            kasted = (
                steam_id in kills_by_round[round_num]
                or steam_id in assists_by_round[round_num]
                or steam_id not in deaths_by_round[round_num]  # Survived
                or (round_num, steam_id) in traded
            )
            if kasted:
                _ensure(stats, steam_id).kast_rounds += 1


def _ensure(stats: dict[int, PlayerStats], steam_id: int) -> PlayerStats:
    if steam_id not in stats:
        stats[steam_id] = PlayerStats(steam_id=steam_id)
    return stats[steam_id]


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


__all__ = ["compute_kast"]
