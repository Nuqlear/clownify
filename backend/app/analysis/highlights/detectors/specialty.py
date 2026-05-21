"""Specialty-kill + mechanical detectors.

  * ``SpecialtyKillsDetector`` — one row per knife / grenade / smoke kill
    (emits the relevant ``HighlightType`` per row).
  * ``NoscopeKillDetector`` — one row per AWP/SSG no-scope kill.
  * ``AwpCollatDetector`` — two AWP kills inside the same bullet's tick
    window (pen double).
  * ``MultiBlindDetector`` — one flash that blinded 2+ enemies for ≥ 1s
    each.
  * ``FlashAssistRoundDetector`` — friend set up 2+ flash-assisted kills
    in one round.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.analysis.highlights.detectors.base import (
    Detector,
    DetectionContext,
    HighlightCandidateDetected,
)
from app.analysis.highlights.types import HighlightType
from app.analysis.core.weapons import WeaponKind, classify_weapon

# Multi-blind: each enemy must be blinded for ≥ this duration to count.
# Under 1s is barely useful — the enemy turns around faster than they can
# be killed. 1.0s catches real pop flashes.
MULTI_BLIND_MIN_DURATION_S = 1.0

# Flash-assist-round threshold (was 3, lowered to 2 — 3+ is genuinely
# rare and 2 captures the "set up two kills with one flash effort" shape).
FLASH_ASSIST_ROUND_THRESHOLD = 2

# AWP collateral: two kills by the same attacker within this many ticks
# count as a single-bullet penetration double. 4 ticks ≈ 62 ms.
AWP_COLLAT_TICK_WINDOW = 4


# Kill-weapon classification → highlight type. Smoke kill is detected via
# the ``thrusmoke`` / ``through_smoke`` flags on the kill row, not via the
# weapon kind, so it's not in this table.
_KIND_TO_TYPE: dict[WeaponKind, HighlightType] = {
    WeaponKind.KNIFE: HighlightType.KNIFE_KILL,
    WeaponKind.GRENADE_HE: HighlightType.GRENADE_KILL,
    WeaponKind.GRENADE_FIRE: HighlightType.GRENADE_KILL,
}


class SpecialtyKillsDetector(Detector):
    """Knife / grenade / smoke kills — one row per kill."""

    key = HighlightType.KNIFE_KILL

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for k in ctx.iter_kills():
            if not ctx.is_friend(k.attacker) or k.attacker == k.victim:
                continue
            assert k.attacker is not None

            type_ = _KIND_TO_TYPE.get(classify_weapon(k.weapon))
            if type_ is None and (k.raw.get("thrusmoke") or k.raw.get("through_smoke")):
                type_ = HighlightType.SMOKE_KILL
            if type_ is None:
                continue

            out.append(
                ctx.make_candidate(
                    type=type_,
                    player_steam_id=k.attacker,
                    round_number=k.round_num,
                    tick_start=k.tick,
                    tick_end=k.tick,
                    description=f"{type_.value.replace('_', ' ').title()}, round {k.round_num}",
                )
            )
        return out


class NoscopeKillDetector(Detector):
    """AWP / SSG kill without scoping in. One row per kill."""

    key = HighlightType.NOSCOPE_KILL

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for k in ctx.iter_kills():
            if not (k.raw.get("noscope") or k.raw.get("no_scope")):
                continue
            if not ctx.is_friend(k.attacker) or k.attacker == k.victim:
                continue
            assert k.attacker is not None
            out.append(
                ctx.make_candidate(
                    type=HighlightType.NOSCOPE_KILL,
                    player_steam_id=k.attacker,
                    round_number=k.round_num,
                    tick_start=k.tick,
                    tick_end=k.tick,
                    description=f"Noscope kill, round {k.round_num}",
                )
            )
        return out


class AwpCollatDetector(Detector):
    """AWP one-bullet double: two AWP kills by the same attacker within
    ~4 ticks. Per CS2 mechanics, the AWP can't fire twice in 4 ticks —
    so two AWP kills in that window must be a single bullet penetrating
    one player into another."""

    key = HighlightType.AWP_COLLAT

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        awp_kills: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
        for k in ctx.iter_kills():
            if not ctx.is_friend(k.attacker) or k.attacker == k.victim:
                continue
            if classify_weapon(k.weapon) is not WeaponKind.AWP:
                continue
            assert k.attacker is not None
            awp_kills[(k.round_num, k.attacker)].append(
                {"tick": k.tick, "penetrated": bool(k.raw.get("penetrated"))}
            )

        out: list[HighlightCandidateDetected] = []
        emitted: set[tuple[int, int]] = set()
        for (round_num, attacker), kills in awp_kills.items():
            kills.sort(key=lambda x: int(x["tick"]))
            for i in range(len(kills) - 1):
                t0 = int(kills[i]["tick"])
                t1 = int(kills[i + 1]["tick"])
                if t1 - t0 > AWP_COLLAT_TICK_WINDOW:
                    continue
                if not (kills[i]["penetrated"] or kills[i + 1]["penetrated"]):
                    # Suspicious — could be awpy double-event noise. Skip.
                    continue
                if (round_num, attacker) in emitted:
                    continue
                out.append(
                    ctx.make_candidate(
                        type=HighlightType.AWP_COLLAT,
                        player_steam_id=attacker,
                        round_number=round_num,
                        tick_start=t0,
                        tick_end=t1,
                        description=f"AWP one-bullet double, round {round_num}",
                    )
                )
                emitted.add((round_num, attacker))
                break
        return out


class MultiBlindDetector(Detector):
    """A single flash that blinded 2+ enemies for ≥ 1s each.

    A flash that detonates produces one ``player_blind`` row per affected
    player at the same tick. Group by (attacker, round, tick) — one
    grouping == one thrown flash — and count distinct enemy victims with
    duration ≥ MULTI_BLIND_MIN_DURATION_S.
    """

    key = HighlightType.MULTI_BLIND

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        groups: dict[tuple[int, int, int], set[int]] = defaultdict(set)
        for f in ctx.iter_flashes():
            if f.attacker is None or f.victim is None or f.attacker == f.victim:
                continue
            if not ctx.is_friend(f.attacker):
                continue
            if f.duration is None or f.duration < MULTI_BLIND_MIN_DURATION_S:
                continue
            if ctx.are_teammates(f.round_num, f.attacker, f.victim):
                continue  # teammate blind, not what we're after
            groups[(f.attacker, f.round_num, f.tick)].add(f.victim)

        out: list[HighlightCandidateDetected] = []
        for (attacker, round_num, tick), victims in groups.items():
            if len(victims) < 2:
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.MULTI_BLIND,
                    player_steam_id=attacker,
                    round_number=round_num,
                    tick_start=tick,
                    tick_end=tick,
                    description=f"Flashed {len(victims)} enemies, round {round_num}",
                )
            )
        return out


class FlashAssistRoundDetector(Detector):
    """Friend got 2+ flash-assisted kills in one round.

    awpy marks flash-assisted kills via ``assistedflash=true`` on the kill
    row, with ``assister_steamid`` pointing at the flasher. We attribute
    the highlight to the flasher.
    """

    key = HighlightType.FLASH_ASSIST_ROUND

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        counts: dict[tuple[int, int], list[int]] = defaultdict(list)
        for k in ctx.iter_kills():
            if not k.raw.get("assistedflash"):
                continue
            assister_raw = k.raw.get("assister_steamid")
            try:
                assister = int(assister_raw) if assister_raw is not None else None
            except (TypeError, ValueError):
                assister = None
            if assister is None or assister not in ctx.friends:
                continue
            counts[(k.round_num, assister)].append(k.tick)

        out: list[HighlightCandidateDetected] = []
        for (round_num, assister), ticks in counts.items():
            if len(ticks) < FLASH_ASSIST_ROUND_THRESHOLD:
                continue
            ticks.sort()
            out.append(
                ctx.make_candidate(
                    type=HighlightType.FLASH_ASSIST_ROUND,
                    player_steam_id=assister,
                    round_number=round_num,
                    tick_start=ticks[0],
                    tick_end=ticks[-1],
                    description=f"{len(ticks)} flash-assisted kills, round {round_num}",
                )
            )
        return out


__all__ = [
    "AWP_COLLAT_TICK_WINDOW",
    "AwpCollatDetector",
    "FLASH_ASSIST_ROUND_THRESHOLD",
    "FlashAssistRoundDetector",
    "MULTI_BLIND_MIN_DURATION_S",
    "MultiBlindDetector",
    "NoscopeKillDetector",
    "SpecialtyKillsDetector",
]
