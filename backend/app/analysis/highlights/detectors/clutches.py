"""Clutch + clutch-shape defuse detectors.

* ``ClutchDetector`` — 1vN clutches won, where N ∈ {2, 3, 4, 5}.
* ``ClutchDefuseDetector`` — CT round won by defuse with the friend as
  the lone surviving CT.
* ``LastSecondDefuseDetector`` — bomb defused with under 2s of fuse
  left (neutral polarity).
"""

from __future__ import annotations

from collections import Counter, defaultdict

from app.analysis.highlights.detectors.base import (
    Detector,
    DetectionContext,
    HighlightCandidateDetected,
)
from app.analysis.core.side import Side
from app.analysis.core.values import RoundWinType
from app.analysis.highlights.types import HighlightType

# Last-second defuse: bomb defused with under this many ticks of fuse left.
LAST_SECOND_DEFUSE_MAX_REMAINING_TICKS = 2 * 64  # 2 seconds


class ClutchDetector(Detector):
    """1vN clutches won, N ∈ {2,3,4,5}. All tiers emit unconditionally;
    rarity is reflected in ``base_score`` rather than a meaningfulness gate."""

    key = HighlightType.CLUTCH_1V5_WON

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        kills_by_round: dict[int, list[tuple[int, int, Side | None]]] = defaultdict(list)
        for k in ctx.iter_kills():
            if k.victim is None:
                continue
            kills_by_round[k.round_num].append((k.tick, k.victim, k.victim_side))

        out: list[HighlightCandidateDetected] = []
        for round_num, kills in kills_by_round.items():
            round_meta = ctx.rounds_by_num.get(round_num)
            roster = ctx.rosters.get(round_num, {})
            if round_meta is None or not roster:
                continue

            t_alive: set[int] = {sid for sid, side in roster.items() if side == Side.T}
            ct_alive: set[int] = {sid for sid, side in roster.items() if side == Side.CT}

            kills.sort(key=lambda x: x[0])
            for tick, victim_id, victim_side in kills:
                side = victim_side or ctx.roster_side(round_num, victim_id)
                if side is Side.T:
                    t_alive.discard(victim_id)
                elif side is Side.CT:
                    ct_alive.discard(victim_id)

                clutcher: int | None = None
                opponents = 0
                clutcher_side: Side | None = None
                if len(t_alive) == 1 and len(ct_alive) >= 1:
                    clutcher = next(iter(t_alive))
                    opponents = len(ct_alive)
                    clutcher_side = Side.T
                elif len(ct_alive) == 1 and len(t_alive) >= 1:
                    clutcher = next(iter(ct_alive))
                    opponents = len(t_alive)
                    clutcher_side = Side.CT

                if clutcher is None or clutcher_side is None or clutcher not in ctx.friends:
                    continue
                if not (2 <= opponents <= 5):
                    continue
                if round_meta.winner_side is not clutcher_side:
                    break

                type_ = f"clutch_1v{opponents}_won"
                clutch_end_tick = (
                    int(round_meta.end_tick) if round_meta.end_tick is not None else tick
                )
                out.append(
                    ctx.make_candidate(
                        type=type_,
                        player_steam_id=clutcher,
                        round_number=round_num,
                        tick_start=tick,
                        tick_end=clutch_end_tick,
                        description=f"1v{opponents} clutch won, round {round_num}",
                        actor_side=clutcher_side,
                        is_round_ender=True,
                    )
                )
                break
        return out


class ClutchDefuseDetector(Detector):
    """Defuses won where the friend was the lone CT alive (1vN-style)."""

    key = HighlightType.CLUTCH_DEFUSE

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        kills_by_round: dict[int, list[tuple[int, Side | None]]] = defaultdict(list)
        for k in ctx.iter_kills():
            if k.victim is None:
                continue
            kills_by_round[k.round_num].append((k.victim, k.victim_side))

        out: list[HighlightCandidateDetected] = []
        for round_num, kills in kills_by_round.items():
            r = ctx.rounds_by_num.get(round_num)
            if r is None or r.win_type is not RoundWinType.DEFUSE or r.winner_side is not Side.CT:
                continue
            roster = ctx.rosters.get(round_num, {})
            ct_roster = {sid for sid, side in roster.items() if side == Side.CT}
            deaths = Counter(s for _vid, s in kills)
            if deaths.get(Side.CT, 0) < 4:
                continue
            dead_cts = {vid for vid, s in kills if s is Side.CT}
            survivors = ct_roster - dead_cts
            if len(survivors) != 1:
                continue
            defuser = next(iter(survivors))
            if defuser not in ctx.friends:
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.CLUTCH_DEFUSE,
                    player_steam_id=defuser,
                    round_number=round_num,
                    tick_start=int(r.bomb_plant_tick or 0),
                    tick_end=int(r.defuse_tick or r.bomb_plant_tick or 0),
                    description=f"Clutch defuse, round {round_num}",
                    actor_side=Side.CT,
                    is_round_ender=True,
                )
            )
        return out


class LastSecondDefuseDetector(Detector):
    """Bomb defused with < 2 seconds of fuse remaining (neutral)."""

    key = HighlightType.LAST_SECOND_DEFUSE

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for r in ctx.rounds:
            if r.win_type is not RoundWinType.DEFUSE or r.defuse_time_remaining_seconds is None:
                continue
            if r.defuse_time_remaining_seconds * 64 > LAST_SECOND_DEFUSE_MAX_REMAINING_TICKS:
                continue
            # Credit MVP — the defuser is most often the MVP of a defuse round.
            if r.mvp_steam_id is None or r.mvp_steam_id not in ctx.friends:
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.LAST_SECOND_DEFUSE,
                    player_steam_id=r.mvp_steam_id,
                    round_number=r.round_number,
                    tick_start=int(r.bomb_plant_tick or 0),
                    tick_end=int(r.defuse_tick or r.bomb_plant_tick or 0),
                    description=(
                        f"Defuse with {r.defuse_time_remaining_seconds:.1f}s left, "
                        f"round {r.round_number}"
                    ),
                    is_round_ender=True,
                )
            )
        return out


__all__ = [
    "ClutchDefuseDetector",
    "ClutchDetector",
    "LAST_SECOND_DEFUSE_MAX_REMAINING_TICKS",
    "LastSecondDefuseDetector",
]
