"""DEPRECATED — re-export shim. Import from ``app.analysis.stats.purchases`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.stats.purchases import DEFUSER_SUBSTRING, compute_purchases

__all__ = ["DEFUSER_SUBSTRING", "compute_purchases"]
