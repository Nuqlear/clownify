"""Round outcome classification + duration + running-score annotators."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.analysis.core.classify import classify_win_type
from app.analysis.core.side import Side, parse_side
from app.analysis.core.values import RoundWinType

if TYPE_CHECKING:
    from app.analysis.rounds.round_meta import RoundMeta


def classify_round_outcome(
    row: dict[str, Any],
) -> tuple[str | None, Side | None, RoundWinType | None]:
    """Translate awpy's round-end fields to (outcome, winner_side, win_type)."""
    winner = parse_side(row.get("winner") or row.get("winning_side"))
    reason = row.get("round_end_reason") or row.get("reason")
    win_type = classify_win_type(reason)
    if winner is Side.T:
        return "T_win", Side.T, win_type
    if winner is Side.CT:
        return "CT_win", Side.CT, win_type
    return None, None, win_type


def annotate_running_scores(rounds: list[RoundMeta]) -> None:
    """Set ``t_score_before`` / ``ct_score_before`` by walking sorted rounds."""
    t_total = 0
    ct_total = 0
    for r in rounds:
        r.t_score_before = t_total
        r.ct_score_before = ct_total
        if r.winner_side is Side.T:
            t_total += 1
        elif r.winner_side is Side.CT:
            ct_total += 1


def annotate_duration(meta: RoundMeta, row: dict[str, Any]) -> None:
    start = row.get("start_tick") or row.get("freeze_end")
    end = row.get("end_tick") or row.get("end")
    tickrate = row.get("tickrate") or 64
    if isinstance(start, (int, float)):
        meta.start_tick = int(start)
    if isinstance(end, (int, float)):
        meta.end_tick = int(end)
    if isinstance(start, (int, float)) and isinstance(end, (int, float)) and tickrate:
        meta.duration_seconds = float(end - start) / float(tickrate)


__all__ = ["annotate_duration", "annotate_running_scores", "classify_round_outcome"]
