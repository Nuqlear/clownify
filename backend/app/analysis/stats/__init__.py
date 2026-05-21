"""``stats`` package — per-player per-match statistics."""

from __future__ import annotations

from app.analysis.stats.base import ComputeContext, StatComputer
from app.analysis.stats.clutches import compute_clutches
from app.analysis.stats.counting import compute_counting_stats
from app.analysis.stats.economy import compute_economy
from app.analysis.stats.kast import compute_kast
from app.analysis.stats.player_stats import PlayerStats, adr
from app.analysis.stats.registry import run_all_computers
from app.analysis.stats.trades import TradeEvent, compute_trades
from app.analysis.stats.utility import compute_utility

__all__ = [
    "ComputeContext",
    "PlayerStats",
    "StatComputer",
    "TradeEvent",
    "adr",
    "compute_clutches",
    "compute_counting_stats",
    "compute_economy",
    "compute_kast",
    "compute_trades",
    "compute_utility",
    "run_all_computers",
]
