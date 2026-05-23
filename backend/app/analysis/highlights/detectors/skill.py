"""Skill-shape detectors.

These are the "carry" highlights — moments where the friend put in
mechanical or round-game work. Includes aces, sliding-window multi-kill
bursts, AWP multi-frag, wallbang multi, util-heavy rounds, clean rounds,
and pistol-round MVPs.
"""

from __future__ import annotations

from collections import defaultdict

from app.analysis.highlights.detectors.base import (
    Detector,
    DetectionContext,
    HighlightCandidateDetected,
)
from app.analysis.core.weapons import WeaponKind, classify_weapon, is_explosive_or_fire
from app.analysis.highlights.types import HighlightType
from app.analysis.highlights.weights import PISTOL_ROUND_NUMBERS

# 5-second multi-kill window in 64-tick units.
MULTI_KILL_WINDOW_TICKS = 5 * 64

# Threshold: ≥ this much grenade damage in one round → util-heavy.
UTIL_HEAVY_DAMAGE_THRESHOLD = 50


class AceDetector(Detector):
    """5-kill rounds. Aces always emit; doubles/triples/quads don't.

    Team-kills don't count toward the 5: a 4-enemies-plus-1-teammate round
    is not an ace.
    """

    key = HighlightType.ACE

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        by_round: dict[int, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
        for k in ctx.iter_kills():
            if not ctx.is_friend(k.attacker) or k.attacker == k.victim:
                continue
            if ctx.are_teammates(k.round_num, k.attacker, k.victim):
                continue
            assert k.attacker is not None  # narrowed by is_friend
            by_round[k.round_num][k.attacker].append(k.tick)

        out: list[HighlightCandidateDetected] = []
        for round_num, by_attacker in by_round.items():
            for steam_id, ticks in by_attacker.items():
                if len(ticks) < 5:
                    continue
                ticks.sort()
                out.append(
                    ctx.make_candidate(
                        type=HighlightType.ACE,
                        player_steam_id=steam_id,
                        round_number=round_num,
                        tick_start=ticks[0],
                        tick_end=ticks[-1],
                        description=f"Ace, round {round_num}",
                    )
                )
        return out


class MultiKillBurstDetector(Detector):
    """3+ kills inside a 5-second sliding window — emits the largest tier.

    One row per (player, round) burst. The tier is the largest N reached
    in any 320-tick window.
    """

    key = HighlightType.MULTI_KILL_3_IN_5S

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        by_player: dict[tuple[int, int], list[int]] = defaultdict(list)
        for k in ctx.iter_kills():
            if not ctx.is_friend(k.attacker) or k.attacker == k.victim:
                continue
            if ctx.are_teammates(k.round_num, k.attacker, k.victim):
                continue
            assert k.attacker is not None
            by_player[(k.round_num, k.attacker)].append(k.tick)

        out: list[HighlightCandidateDetected] = []
        for (round_num, steam_id), ticks in by_player.items():
            ticks.sort()
            best_n = 0
            best_window: tuple[int, int] = (0, 0)
            i = 0
            for j in range(len(ticks)):
                while ticks[j] - ticks[i] > MULTI_KILL_WINDOW_TICKS:
                    i += 1
                n = j - i + 1
                if n > best_n:
                    best_n = n
                    best_window = (ticks[i], ticks[j])
            if best_n < 3:
                continue
            tier = min(best_n, 5)
            type_ = f"multi_kill_{tier}_in_5s"
            out.append(
                ctx.make_candidate(
                    type=type_,
                    player_steam_id=steam_id,
                    round_number=round_num,
                    tick_start=best_window[0],
                    tick_end=best_window[1],
                    description=f"{tier}K in 5s, round {round_num}",
                )
            )
        return out


class AwpMultiFragDetector(Detector):
    """Rounds where a friend got 3+ AWP kills."""

    key = HighlightType.AWP_MULTI_FRAG

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        counts: dict[tuple[int, int], list[int]] = defaultdict(list)
        for k in ctx.iter_kills():
            if not ctx.is_friend(k.attacker) or k.attacker == k.victim:
                continue
            if classify_weapon(k.weapon) is not WeaponKind.AWP:
                continue
            assert k.attacker is not None
            counts[(k.round_num, k.attacker)].append(k.tick)

        out: list[HighlightCandidateDetected] = []
        for (round_num, steam_id), ticks in counts.items():
            if len(ticks) < 3:
                continue
            ticks.sort()
            out.append(
                ctx.make_candidate(
                    type=HighlightType.AWP_MULTI_FRAG,
                    player_steam_id=steam_id,
                    round_number=round_num,
                    tick_start=ticks[0],
                    tick_end=ticks[-1],
                    description=f"{len(ticks)} AWP kills, round {round_num}",
                )
            )
        return out


class WallbangMultiDetector(Detector):
    """Rounds where a friend got 2+ wallbang kills."""

    key = HighlightType.WALLBANG_MULTI

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        counts: dict[tuple[int, int], list[int]] = defaultdict(list)
        for k in ctx.iter_kills():
            if not ctx.is_friend(k.attacker) or k.attacker == k.victim:
                continue
            if not (k.raw.get("penetrated") or k.raw.get("is_wallbang")):
                continue
            assert k.attacker is not None
            counts[(k.round_num, k.attacker)].append(k.tick)

        out: list[HighlightCandidateDetected] = []
        for (round_num, steam_id), ticks in counts.items():
            if len(ticks) < 2:
                continue
            ticks.sort()
            out.append(
                ctx.make_candidate(
                    type=HighlightType.WALLBANG_MULTI,
                    player_steam_id=steam_id,
                    round_number=round_num,
                    tick_start=ticks[0],
                    tick_end=ticks[-1],
                    description=f"{len(ticks)} wallbang kills, round {round_num}",
                )
            )
        return out


class UtilHeavyRoundDetector(Detector):
    """Rounds where a friend dealt 50+ damage from grenades (HE+molotov)."""

    key = HighlightType.UTIL_HEAVY_ROUND

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        totals: dict[tuple[int, int], int] = defaultdict(int)
        ranges: dict[tuple[int, int], tuple[int, int]] = {}
        for d in ctx.iter_damages():
            if not ctx.is_friend(d.attacker) or d.attacker == d.victim:
                continue
            if not is_explosive_or_fire(d.weapon):
                continue
            if d.amount <= 0:
                continue
            assert d.attacker is not None
            key = (d.round_num, d.attacker)
            totals[key] += d.amount
            start, end = ranges.get(key, (d.tick, d.tick))
            ranges[key] = (min(start, d.tick), max(end, d.tick))

        out: list[HighlightCandidateDetected] = []
        for (round_num, steam_id), total in totals.items():
            if total < UTIL_HEAVY_DAMAGE_THRESHOLD:
                continue
            start, end = ranges[(round_num, steam_id)]
            out.append(
                ctx.make_candidate(
                    type=HighlightType.UTIL_HEAVY_ROUND,
                    player_steam_id=steam_id,
                    round_number=round_num,
                    tick_start=start,
                    tick_end=end,
                    description=f"{total} util damage, round {round_num}",
                )
            )
        return out


class PistolRoundMvpDetector(Detector):
    """Pistol round MVPs (round 1, 13, 25, 31) by a registered friend."""

    key = HighlightType.PISTOL_ROUND_MVP

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for r in ctx.rounds:
            if r.round_number not in PISTOL_ROUND_NUMBERS:
                continue
            if r.mvp_steam_id is None or r.mvp_steam_id not in ctx.friends:
                continue
            # Use the round's actual tick bounds so replay loads the right
            # slice. tick_start=0 would point at the demo origin, which on
            # round 13/25/31 is a different round entirely.
            if r.start_tick is None or r.end_tick is None:
                tick_start = 0
                tick_end = int(r.duration_seconds or 0) * 64
            else:
                tick_start = r.start_tick
                tick_end = r.end_tick
            out.append(
                ctx.make_candidate(
                    type=HighlightType.PISTOL_ROUND_MVP,
                    player_steam_id=r.mvp_steam_id,
                    round_number=r.round_number,
                    tick_start=tick_start,
                    tick_end=tick_end,
                    description=f"Pistol round MVP, round {r.round_number}",
                )
            )
        return out


class CleanRoundDetector(Detector):
    """Friend alive at round end, got 3+ kills, took 0 HP damage.

    "Alive at round end" = friend never appears as a victim in any kill.
    "0 damage taken" = no damages row with victim=friend and attacker !=
    friend (self-damage from own grenades doesn't disqualify).
    """

    key = HighlightType.CLEAN_ROUND

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        kills_by_round_friend: dict[tuple[int, int], list[int]] = defaultdict(list)
        victims_per_round: dict[int, set[int]] = defaultdict(set)

        for k in ctx.iter_kills():
            if k.victim is not None:
                victims_per_round[k.round_num].add(k.victim)
            if not ctx.is_friend(k.attacker) or k.attacker == k.victim:
                continue
            assert k.attacker is not None
            kills_by_round_friend[(k.round_num, k.attacker)].append(k.tick)

        dmg_taken: dict[tuple[int, int], int] = defaultdict(int)
        for d in ctx.iter_damages():
            if d.victim is None or d.victim not in ctx.friends:
                continue
            if d.attacker is not None and d.attacker == d.victim:
                continue  # self-damage doesn't disqualify
            dmg_taken[(d.round_num, d.victim)] += d.amount

        out: list[HighlightCandidateDetected] = []
        for (round_num, friend), kill_ticks in kills_by_round_friend.items():
            if len(kill_ticks) < 3:
                continue
            if friend in victims_per_round.get(round_num, set()):
                continue
            if dmg_taken.get((round_num, friend), 0) > 0:
                continue
            kill_ticks.sort()
            out.append(
                ctx.make_candidate(
                    type=HighlightType.CLEAN_ROUND,
                    player_steam_id=friend,
                    round_number=round_num,
                    tick_start=kill_ticks[0],
                    tick_end=kill_ticks[-1],
                    description=f"Clean round ({len(kill_ticks)}K, 0 dmg taken), round {round_num}",
                )
            )
        return out


__all__ = [
    "AceDetector",
    "AwpMultiFragDetector",
    "CleanRoundDetector",
    "MultiKillBurstDetector",
    "MULTI_KILL_WINDOW_TICKS",
    "PistolRoundMvpDetector",
    "UTIL_HEAVY_DAMAGE_THRESHOLD",
    "UtilHeavyRoundDetector",
    "WallbangMultiDetector",
]
