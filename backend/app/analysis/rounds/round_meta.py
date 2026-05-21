"""``RoundMeta`` dataclass + ``compute_round_meta`` orchestrator.

Reads from a ``ParsedDemo`` and produces one ``RoundMeta`` per round.
Delegates the actual annotation work to sibling modules in ``rounds/``.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.analysis.core.awpy import ROUND_NUM_VARIANTS
from app.analysis.core.side import Side
from app.analysis.core.values import RoundWinType
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.bomb import annotate_bomb_events
from app.analysis.rounds.outcome import (
    annotate_duration,
    annotate_running_scores,
    classify_round_outcome,
)
from app.analysis.rounds.tallies import (
    annotate_damage_totals,
    annotate_mvps,
    annotate_openings_and_winning_kills,
    annotate_util_counts,
)


@dataclass
class RoundMeta:
    round_number: int
    outcome: str | None = None  # "T_win" | "CT_win"
    win_type: RoundWinType | None = None
    winner_side: Side | None = None
    duration_seconds: float | None = None
    # awpy ``rounds_df`` row bounds. Highlight emitters that span a whole
    # round (pistol MVP, clutch defuse fallback) write these into the tick
    # window. ``start_tick`` = freeze-end (round live); ``end_tick`` = round end.
    start_tick: int | None = None
    end_tick: int | None = None

    opening_kill_steam_id: int | None = None
    opening_death_steam_id: int | None = None
    round_winning_kill_steam_id: int | None = None
    mvp_steam_id: int | None = None

    bomb_plant_tick: int | None = None
    bomb_plant_position: dict[str, float] | None = None
    bomb_plant_steam_id: int | None = None  # planter (C4 courier badge)
    defuse_tick: int | None = None
    defuse_time_remaining_seconds: float | None = None
    bomb_defuse_steam_id: int | None = None  # defuser (The Defuser badge)

    damage_t: int = 0
    damage_ct: int = 0
    equipment_value_t: int | None = None
    equipment_value_ct: int | None = None
    util_used_t: int = 0
    util_used_ct: int = 0

    # Running team scores going INTO this round (sums of all prior rounds).
    # Round 1 always has 0/0. Computed after rounds are sorted by round_number.
    t_score_before: int = 0
    ct_score_before: int = 0


def compute_round_meta(parsed: ParsedDemo) -> list[RoundMeta]:
    """Build per-round metadata from the parsed demo."""
    if parsed.rounds is None:
        return []

    rounds: list[RoundMeta] = []
    rounds_df = parsed.rounds

    for row in rounds_df.iter_rows(named=True):
        round_number = 0
        for name in ROUND_NUM_VARIANTS:
            v = row.get(name)
            if v is not None:
                round_number = int(v)
                break
        if round_number == 0:
            continue
        outcome, winner_side, win_type = classify_round_outcome(row)
        meta = RoundMeta(
            round_number=round_number,
            outcome=outcome,
            win_type=win_type,
            winner_side=winner_side,
        )
        annotate_duration(meta, row)
        rounds.append(meta)

    rounds.sort(key=lambda r: r.round_number)
    annotate_running_scores(rounds)
    annotate_openings_and_winning_kills(rounds, parsed)
    annotate_mvps(rounds, parsed)
    annotate_damage_totals(rounds, parsed)
    annotate_util_counts(rounds, parsed)
    annotate_bomb_events(rounds, parsed)
    return rounds


__all__ = ["RoundMeta", "compute_round_meta"]
