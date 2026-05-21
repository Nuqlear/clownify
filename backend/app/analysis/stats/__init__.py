"""``stats`` package — per-player per-match statistics.

Public API re-exported here so external callers keep working:
``from app.analysis.stats import PlayerStats, compute_counting_stats, adr``.
"""

from __future__ import annotations

from app.analysis.stats.alive_time import compute_alive_time
from app.analysis.stats.base import (
    ComputeContext,
    StatComputer,
    StatsAccumulator,
    get_or_create,
)
from app.analysis.stats.clutches import compute_clutches
from app.analysis.stats.counting import compute_counting_stats
from app.analysis.stats.drops import compute_drops
from app.analysis.stats.economy import compute_economy
from app.analysis.stats.kast import compute_kast
from app.analysis.stats.player_stats import PlayerStats, adr
from app.analysis.stats.purchases import compute_purchases
from app.analysis.stats.registry import ALL_COMPUTERS, run_all_computers
from app.analysis.stats.trades import TradeEvent, compute_trades
from app.analysis.stats.utility import compute_utility

__all__ = [
    "ALL_COMPUTERS",
    "ComputeContext",
    "PlayerStats",
    "StatComputer",
    "StatsAccumulator",
    "TradeEvent",
    "adr",
    "compute_alive_time",
    "compute_clutches",
    "compute_counting_stats",
    "compute_drops",
    "compute_economy",
    "compute_kast",
    "compute_purchases",
    "compute_trades",
    "compute_utility",
    "get_or_create",
    "run_all_computers",
]
