"""``StatComputer`` registry + ``run_all_computers`` orchestrator.

Populated in commit 7 alongside the parser_worker rewrite, where each
``compute_X`` function becomes an ``XComputer.compute(ctx)`` method.
"""

from __future__ import annotations

from app.analysis.stats.base import ComputeContext, StatComputer
from app.analysis.stats.player_stats import PlayerStats

ALL_COMPUTERS: list[StatComputer] = []


def run_all_computers(ctx: ComputeContext) -> dict[int, PlayerStats]:
    """Run every registered computer against ``ctx`` and return the stats dict."""
    for computer in ALL_COMPUTERS:
        computer.compute(ctx)
    return ctx.stats.as_dict()


__all__ = ["ALL_COMPUTERS", "run_all_computers"]
