"""DEPRECATED — re-export shim. Import from ``app.analysis.rounds`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.rounds.outcome import annotate_running_scores as _annotate_running_scores
from app.analysis.rounds.round_meta import RoundMeta, compute_round_meta

__all__ = ["RoundMeta", "_annotate_running_scores", "compute_round_meta"]
