"""ALL_DETECTORS registry + ``detect_highlights`` runner.

Each detector lives in a sibling module — ``skill``, ``specialty``,
``clutches``, ``neutral``, ``lowlights``. This file just registers them
and orchestrates ``DetectionContext`` setup.
"""

from __future__ import annotations

from app.analysis.core.side import Side
from app.analysis.highlights.detectors.base import (
    Detector,
    DetectionContext,
    HighlightCandidateDetected,
)
from app.analysis.highlights.detectors.clutches import (
    ClutchDefuseDetector,
    ClutchDetector,
    LastSecondDefuseDetector,
)
from app.analysis.highlights.detectors.lowlights import (
    EcoVictimDetector,
    GotBurnedToDeathDetector,
    GotKnifedDetector,
    NadeInHandAtDeathDetector,
    SelfFlashThenDiedDetector,
    SelfKillDetector,
    TeamDamageHighDetector,
    TeamFlashLongDetector,
    TeamKillDetector,
    WhiffedAwpDetector,
    ZeroDamageRoundDetector,
)
from app.analysis.highlights.detectors.neutral import KnifeFightDetector
from app.analysis.highlights.detectors.skill import (
    AceDetector,
    AwpMultiFragDetector,
    CleanRoundDetector,
    MultiKillBurstDetector,
    PistolRoundMvpDetector,
    UtilHeavyRoundDetector,
    WallbangMultiDetector,
)
from app.analysis.highlights.detectors.specialty import (
    AwpCollatDetector,
    FlashAssistRoundDetector,
    MultiBlindDetector,
    NoscopeKillDetector,
    SpecialtyKillsDetector,
)
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.round_meta import RoundMeta

# Order matches the legacy orchestrator so tie-break order is preserved.
# Within a polarity the UI re-sorts by significance_score; this order is
# mostly cosmetic past that.
ALL_DETECTORS: list[Detector] = [
    AceDetector(),
    MultiKillBurstDetector(),
    ClutchDetector(),
    SpecialtyKillsDetector(),
    AwpMultiFragDetector(),
    WallbangMultiDetector(),
    UtilHeavyRoundDetector(),
    PistolRoundMvpDetector(),
    ClutchDefuseDetector(),
    CleanRoundDetector(),
    TeamKillDetector(),
    SelfKillDetector(),
    SelfFlashThenDiedDetector(),
    TeamFlashLongDetector(),
    TeamDamageHighDetector(),
    GotKnifedDetector(),
    GotBurnedToDeathDetector(),
    NadeInHandAtDeathDetector(),
    ZeroDamageRoundDetector(),
    WhiffedAwpDetector(),
    EcoVictimDetector(),
    NoscopeKillDetector(),
    AwpCollatDetector(),
    MultiBlindDetector(),
    FlashAssistRoundDetector(),
    KnifeFightDetector(),
    LastSecondDefuseDetector(),
]


def detect_highlights(
    parsed: ParsedDemo,
    *,
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, Side]],
    friend_steam_ids: set[int],
) -> list[HighlightCandidateDetected]:
    """Run every registered detector against the parsed demo."""
    ctx = DetectionContext(
        parsed=parsed,
        rounds=rounds,
        rosters=rosters,
        friend_steam_ids=friend_steam_ids,
    )
    out: list[HighlightCandidateDetected] = []
    for detector in ALL_DETECTORS:
        out.extend(detector.detect(ctx))
    return out


__all__ = ["ALL_DETECTORS", "detect_highlights"]
