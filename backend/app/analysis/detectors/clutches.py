"""Clutch + clutch-shape defuse detectors.

  * ``ClutchDetector`` — 1vN clutches won, where N ∈ {2, 3, 4, 5}.
  * ``ClutchDefuseDetector`` — CT round won by defuse with the friend as
    the lone surviving CT.
  * ``LastSecondDefuseDetector`` — bomb defused with under 2s of fuse
    left (neutral polarity).
"""

from __future__ import annotations

from collections import Counter, defaultdict

from app.analysis.detectors.base import (
    Detector,
    DetectionContext,
    HighlightCandidateDetected,
)
from app.analysis.highlight_types import HighlightType
from app.analysis.round_meta import RoundMeta
from app.analysis.side import Side

# Thresholds for `clutch_is_meaningful` gate.
ECO_EQUIP_CEILING = 2000
FULL_BUY_EQUIP_FLOOR = 3500
LATE_ROUND_THRESHOLD = 12
CLOSE_SCORE_GAP = 2
OVERTIME_ROUND_THRESHOLD = 24

# Last-second defuse: bomb defused with under this many ticks of fuse left.
LAST_SECOND_DEFUSE_MAX_REMAINING_TICKS = 2 * 64  # 2 seconds


class ClutchDetector(Detector):
    """1vN clutches won (N ∈ {2,3,4,5}). 1v5 always emits; 1v2/1v3/1v4
    require `_clutch_is_meaningful` (overtime, eco vs full buy, or
    late + close score). 1v1 dropped from the catalog."""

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
                if round_meta.winner_side != clutcher_side.value:
                    break

                if opponents < 5 and not _clutch_is_meaningful(
                    round_meta=round_meta,
                    clutcher=clutcher,
                    clutcher_side=clutcher_side,
                    roster=roster,
                    round_start_equip=ctx.round_start_equip,
                ):
                    break

                type_ = f"clutch_1v{opponents}_won"
                clutch_end_tick = int(round_meta.end_tick) if round_meta.end_tick is not None else tick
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
            if r is None or r.win_type != "defuse" or r.winner_side != Side.CT.value:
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
            if r.win_type != "defuse" or r.defuse_time_remaining_seconds is None:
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


def _clutch_is_meaningful(
    *,
    round_meta: RoundMeta,
    clutcher: int,
    clutcher_side: Side,
    roster: dict[int, str],
    round_start_equip: dict[tuple[int, int], int],
) -> bool:
    """Gate for 1v2/1v3/1v4 clutch highlights — see design.md D2.

    Holds when any of:
      * Overtime (round_number > 24);
      * Eco/half-buy clutcher (< 2000) vs full-buy opponents (avg > 3500);
      * Late regulation (round >= 12) AND close score (|gap| <= 2).
    """
    if round_meta.round_number > OVERTIME_ROUND_THRESHOLD:
        return True

    score_gap = abs(round_meta.t_score_before - round_meta.ct_score_before)
    if round_meta.round_number >= LATE_ROUND_THRESHOLD and score_gap <= CLOSE_SCORE_GAP:
        return True

    clutcher_equip = round_start_equip.get((round_meta.round_number, clutcher))
    if clutcher_equip is None or clutcher_equip >= ECO_EQUIP_CEILING:
        return False

    opponent_side = clutcher_side.opposite.value
    opponent_ids = [sid for sid, side in roster.items() if side == opponent_side]
    opp_equips = [
        round_start_equip[(round_meta.round_number, sid)]
        for sid in opponent_ids
        if (round_meta.round_number, sid) in round_start_equip
    ]
    if not opp_equips:
        return False
    avg_opp = sum(opp_equips) / len(opp_equips)
    return avg_opp > FULL_BUY_EQUIP_FLOOR


__all__ = [
    "CLOSE_SCORE_GAP",
    "ClutchDefuseDetector",
    "ClutchDetector",
    "ECO_EQUIP_CEILING",
    "FULL_BUY_EQUIP_FLOOR",
    "LAST_SECOND_DEFUSE_MAX_REMAINING_TICKS",
    "LATE_ROUND_THRESHOLD",
    "LastSecondDefuseDetector",
    "OVERTIME_ROUND_THRESHOLD",
]
