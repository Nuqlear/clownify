"""DEPRECATED — re-export shim. Import from ``app.analysis.rounds.rosters`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.rounds.rosters import build_team_rosters, starting_sides

__all__ = ["build_team_rosters", "starting_sides"]
