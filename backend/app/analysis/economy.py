"""DEPRECATED — re-export shim. Import from ``app.analysis.stats.economy`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.stats.economy import PISTOL_ROUNDS, compute_economy

__all__ = ["PISTOL_ROUNDS", "compute_economy"]
