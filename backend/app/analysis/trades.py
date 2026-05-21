"""DEPRECATED — re-export shim. Import from ``app.analysis.stats.trades`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.stats.trades import (
    TICKRATE_DEFAULT,
    TRADE_WINDOW_SECONDS,
    TradeEvent,
    compute_trades,
)

__all__ = ["TICKRATE_DEFAULT", "TRADE_WINDOW_SECONDS", "TradeEvent", "compute_trades"]
