"""Highlight detector framework.

Each rule that scans ``ParsedDemo`` for highlight moments lives as a
``Detector`` subclass in one of the sibling modules:

  * ``skill.py``    — aces, multi-kill bursts, AWP multis, util-heavy
                       rounds, clean rounds, pistol-round MVPs.
  * ``clutches.py`` — 1vN clutches won, clutch defuse, last-second defuse.
  * ``specialty.py`` — knife/grenade/smoke/noscope kills, AWP collat,
                       wallbang multi, multi-blind, flash-assist round.
  * ``lowlights.py`` — team kill, self-frag, self-flash-then-died,
                       team-flash long, team-damage high, got knifed,
                       got burned, nade in hand at death, zero-damage
                       round, whiffed AWP, eco victim.
  * ``neutral.py``  — knife fight.

``detect_highlights`` builds a single ``DetectionContext`` (which
precomputes round-start equip values, roster lookups, and the damage
column name) and runs every detector against it. The orchestration
mirrors the old ``app.analysis.highlights`` module's behaviour 1:1 —
existing call sites (parser_worker, tests) keep working through the
``app.analysis.highlights`` back-compat shim.
"""

from __future__ import annotations

from app.analysis.detectors.base import Detector, DetectionContext
from app.analysis.detectors.clutches import (
    ClutchDefuseDetector,
    ClutchDetector,
    LastSecondDefuseDetector,
)
from app.analysis.detectors.lowlights import (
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
from app.analysis.detectors.neutral import KnifeFightDetector
from app.analysis.detectors.skill import (
    AceDetector,
    AwpMultiFragDetector,
    CleanRoundDetector,
    MultiKillBurstDetector,
    PistolRoundMvpDetector,
    UtilHeavyRoundDetector,
    WallbangMultiDetector,
)
from app.analysis.detectors.specialty import (
    AwpCollatDetector,
    FlashAssistRoundDetector,
    MultiBlindDetector,
    NoscopeKillDetector,
    SpecialtyKillsDetector,
)
from app.analysis.highlight_types import HighlightType
from app.analysis.core.side import Side
from app.analysis.parser import ParsedDemo
from app.analysis.round_meta import RoundMeta

# Order matches the old ``detect_highlights`` orchestrator so any rule
# that emitted one row per round (clutch, clutch-defuse, last-second
# defuse) preserves its tie-break order. Within a polarity, the UI sorts
# by ``significance_score`` so this ordering is mostly cosmetic.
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
) -> list:  # noqa: ANN201  — return type imported lazily by callers
    """Run every registered detector against the parsed demo."""
    ctx = DetectionContext(
        parsed=parsed,
        rounds=rounds,
        rosters=rosters,
        friend_steam_ids=friend_steam_ids,
    )
    out: list = []
    for detector in ALL_DETECTORS:
        out.extend(detector.detect(ctx))
    return out


__all__ = [
    "ALL_DETECTORS",
    "Detector",
    "DetectionContext",
    "HighlightType",
    "detect_highlights",
]
