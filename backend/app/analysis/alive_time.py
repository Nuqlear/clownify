"""DEPRECATED — re-export shim. Import from ``app.analysis.stats.alive_time`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.stats.alive_time import compute_alive_time

__all__ = ["compute_alive_time"]
