"""Back-compat surface for the highlight detector framework.

The actual rule logic now lives in ``app.analysis.detectors`` (one module
per category, one class per rule). This module re-exports the public
names that existing call sites — ``parser_worker``, ``persistence``,
tests — already import:

  * ``detect_highlights`` — the orchestrator
  * ``HighlightCandidateDetected`` — the per-candidate record
  * ``BASE_SCORES`` / ``POLARITY`` / ``LOWLIGHT_TYPES`` / ``NEUTRAL_TYPES``
    (mirrored from ``highlight_types`` so legacy string-keyed call sites
    don't have to be touched)

New code should import directly from ``app.analysis.detectors`` and
``app.analysis.highlight_types``.
"""

from __future__ import annotations

from app.analysis.detectors import detect_highlights
from app.analysis.detectors.base import HighlightCandidateDetected
from app.analysis.highlight_types import (
    BASE_SCORES,
    LOWLIGHT_TYPES,
    NEUTRAL_TYPES,
    POLARITY,
    HighlightType,
    Polarity,
)

# Touch all re-exports so static-analysis treats them as used.
_ = (
    BASE_SCORES,
    HighlightType,
    LOWLIGHT_TYPES,
    NEUTRAL_TYPES,
    POLARITY,
    Polarity,
)

__all__ = [
    "BASE_SCORES",
    "HighlightCandidateDetected",
    "HighlightType",
    "LOWLIGHT_TYPES",
    "NEUTRAL_TYPES",
    "POLARITY",
    "Polarity",
    "detect_highlights",
]
