"""Unit tests for app.analysis.persistence._resolve_premier_rating.

The parser extracts a raw 4-tuple per player (before + predicted_win/loss/tie).
The persistence layer picks which predicted_* is the real "after" by looking
at the player's starting side and the team-identity score. This test pins
down that resolution end-to-end without touching the DB.
"""

from __future__ import annotations

from app.analysis.parsing.premier import PremierRatingProbe
from app.analysis.persistence import _resolve_premier_rating


PROBE = PremierRatingProbe(
    rating_before=10978,
    predicted_win=11461,
    predicted_loss=10855,
    predicted_tie=11035,
)


def test_t_side_win_uses_predicted_win() -> None:
    # Player started on T, T team finished 13-9 → win.
    before, after = _resolve_premier_rating(PROBE, "T", team_t_score=13, team_ct_score=9)
    assert before == 10978
    assert after == 11461


def test_t_side_loss_uses_predicted_loss() -> None:
    before, after = _resolve_premier_rating(PROBE, "T", team_t_score=8, team_ct_score=13)
    assert (before, after) == (10978, 10855)


def test_ct_side_win_uses_predicted_win() -> None:
    # Player started on CT (so won when team_ct_score > team_t_score).
    before, after = _resolve_premier_rating(PROBE, "CT", team_t_score=9, team_ct_score=13)
    assert (before, after) == (10978, 11461)


def test_ct_side_loss_uses_predicted_loss() -> None:
    before, after = _resolve_premier_rating(PROBE, "CT", team_t_score=13, team_ct_score=8)
    assert (before, after) == (10978, 10855)


def test_tie_uses_predicted_tie() -> None:
    # CS2 Premier MR12 allows 12-12 ties.
    before, after = _resolve_premier_rating(PROBE, "T", team_t_score=12, team_ct_score=12)
    assert (before, after) == (10978, 11035)


def test_none_probe_returns_pair_of_none() -> None:
    assert _resolve_premier_rating(None, "T", 13, 9) == (None, None)


def test_missing_side_keeps_before_drops_after() -> None:
    # When we can't tell which side the player started on we still know the
    # pre-match rating, but picking a predicted bucket would be a guess.
    before, after = _resolve_premier_rating(PROBE, None, 13, 9)
    assert before == 10978
    assert after is None


def test_probe_with_partial_nones_propagates() -> None:
    # If the demo carried before but not predicted_win, a winning player
    # ends up with after=None — better than fabricating a value.
    probe = PremierRatingProbe(rating_before=10978, predicted_win=None,
                                predicted_loss=10855, predicted_tie=11035)
    before, after = _resolve_premier_rating(probe, "T", 13, 9)
    assert before == 10978
    assert after is None
