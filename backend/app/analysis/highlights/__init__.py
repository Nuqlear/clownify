"""``highlights`` package — types, weights, and detectors."""

from __future__ import annotations

from app.analysis.highlights.detectors.base import HighlightCandidateDetected
from app.analysis.highlights.detectors.orchestrator import detect_highlights
from app.analysis.highlights.types import (
    BASE_SCORES,
    META,
    HighlightType,
    Polarity,
)
from app.analysis.highlights.weights import (
    MATCH_WEIGHT_CAP,
    STREAK_BREAKER_THRESHOLD,
    match_weight,
    play_weight,
    team_losing_streak,
)

__all__ = [
    "BASE_SCORES",
    "HighlightCandidateDetected",
    "HighlightType",
    "MATCH_WEIGHT_CAP",
    "META",
    "Polarity",
    "STREAK_BREAKER_THRESHOLD",
    "detect_highlights",
    "match_weight",
    "play_weight",
    "team_losing_streak",
]
