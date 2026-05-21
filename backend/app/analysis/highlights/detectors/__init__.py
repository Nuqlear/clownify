"""Re-exports the public surface of the detectors package."""

from __future__ import annotations

from app.analysis.highlights.detectors.base import (
    Detector,
    DetectionContext,
    HighlightCandidateDetected,
)
from app.analysis.highlights.detectors.orchestrator import (
    ALL_DETECTORS,
    detect_highlights,
)
from app.analysis.highlights.types import HighlightType

__all__ = [
    "ALL_DETECTORS",
    "Detector",
    "DetectionContext",
    "HighlightCandidateDetected",
    "HighlightType",
    "detect_highlights",
]
