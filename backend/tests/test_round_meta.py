"""Unit tests for ``app.analysis.round_meta`` helpers."""

from __future__ import annotations

from app.analysis.core.side import Side
from app.analysis.rounds.outcome import annotate_running_scores as _annotate_running_scores
from app.analysis.rounds.round_meta import RoundMeta


def test_running_scores_round_1_is_zero_zero() -> None:
    rounds = [RoundMeta(round_number=1, winner_side=Side.T)]
    _annotate_running_scores(rounds)
    assert (rounds[0].t_score_before, rounds[0].ct_score_before) == (0, 0)


def test_running_scores_accumulate_in_order() -> None:
    rounds = [
        RoundMeta(round_number=1, winner_side=Side.CT),
        RoundMeta(round_number=2, winner_side=Side.CT),
        RoundMeta(round_number=3, winner_side=Side.T),
        RoundMeta(round_number=4, winner_side=Side.T),
        RoundMeta(round_number=5, winner_side=Side.T),
    ]
    _annotate_running_scores(rounds)
    snapshots = [(r.t_score_before, r.ct_score_before) for r in rounds]
    assert snapshots == [(0, 0), (0, 1), (0, 2), (1, 2), (2, 2)]


def test_running_scores_ignores_none_winner() -> None:
    """A round with no winner_side (e.g. malformed awpy row) doesn't advance scores."""
    rounds = [
        RoundMeta(round_number=1, winner_side=Side.T),
        RoundMeta(round_number=2, winner_side=None),
        RoundMeta(round_number=3, winner_side=Side.CT),
    ]
    _annotate_running_scores(rounds)
    assert rounds[2].t_score_before == 1
    assert rounds[2].ct_score_before == 0
