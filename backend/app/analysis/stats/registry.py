"""``StatComputer`` registry + ``run_all_computers`` orchestrator.

Ordering matters:
  - ``CountingStatsComputer`` first — every downstream computer reads from
    ``ctx.stats`` which it populates.
  - ``TradesComputer`` before ``KastComputer`` — KAST's "T" (traded death)
    component reads ``ctx.trades`` which TradesComputer writes.
"""

from __future__ import annotations

from app.analysis.stats.alive_time import AliveTimeComputer
from app.analysis.stats.base import ComputeContext, StatComputer
from app.analysis.stats.clutches import ClutchesComputer
from app.analysis.stats.counting import CountingStatsComputer
from app.analysis.stats.drops import DropsComputer
from app.analysis.stats.economy import EconomyComputer
from app.analysis.stats.kast import KastComputer
from app.analysis.stats.player_stats import PlayerStats
from app.analysis.stats.purchases import PurchasesComputer
from app.analysis.stats.trades import TradesComputer
from app.analysis.stats.utility import UtilityComputer

ALL_COMPUTERS: list[StatComputer] = [
    CountingStatsComputer(),
    TradesComputer(),
    KastComputer(),
    ClutchesComputer(),
    UtilityComputer(),
    EconomyComputer(),
    AliveTimeComputer(),
    PurchasesComputer(),
    DropsComputer(),
]


def run_all_computers(ctx: ComputeContext) -> dict[int, PlayerStats]:
    """Run every registered computer against ``ctx`` and return the stats dict."""
    for computer in ALL_COMPUTERS:
        computer.compute(ctx)
    return ctx.stats.as_dict()


__all__ = ["ALL_COMPUTERS", "run_all_computers"]
