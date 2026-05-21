"""``highlights`` package — types, weights, and detectors.

Re-exports the public surface so external callers keep working:
``from app.analysis.highlights import HighlightType, detect_highlights, ...``.
"""

from __future__ import annotations

from app.analysis.highlights.detectors.base import HighlightCandidateDetected
from app.analysis.highlights.detectors.orchestrator import (
    ALL_DETECTORS,
    detect_highlights,
)
from app.analysis.highlights.types import (
    BASE_SCORES,
    LOWLIGHT_TYPES,
    META,
    NEUTRAL_TYPES,
    POLARITY,
    HighlightType,
    HighlightTypeMeta,
    Polarity,
)
from app.analysis.highlights.weights import (
    MATCH_WEIGHT_CAP,
    PISTOL_ROUND_NUMBERS,
    STREAK_BREAKER_THRESHOLD,
    match_weight,
    play_weight,
    team_losing_streak,
)

__all__ = [
    "ALL_DETECTORS",
    "BASE_SCORES",
    "HighlightCandidateDetected",
    "HighlightType",
    "HighlightTypeMeta",
    "LOWLIGHT_TYPES",
    "MATCH_WEIGHT_CAP",
    "META",
    "NEUTRAL_TYPES",
    "PISTOL_ROUND_NUMBERS",
    "POLARITY",
    "Polarity",
    "STREAK_BREAKER_THRESHOLD",
    "detect_highlights",
    "match_weight",
    "play_weight",
    "team_losing_streak",
]
