"""End-to-end test for the parser_worker._apply_context_weights helper.

Verifies that a synthetic HighlightCandidateDetected goes through the
layering pipeline and emerges with a context_multiplier equal to
match_weight * play_weight for the round in question.
"""

from __future__ import annotations

import math

from app.analysis.core.side import Side
from app.analysis.highlights import HighlightCandidateDetected
from app.analysis.rounds.round_meta import RoundMeta
from app.workers.parser_worker import _apply_context_weights


def _highlight(
    *,
    round_number: int,
    base_score: int = 100,
    type_: str = "ace",
    actor_side: str | None = None,
    is_round_ender: bool = False,
) -> HighlightCandidateDetected:
    return HighlightCandidateDetected(
        type=type_,
        polarity="positive",
        player_steam_id=1,
        round_number=round_number,
        tick_start=100,
        tick_end=200,
        description="test",
        base_score=base_score,
        actor_side=actor_side,
        is_round_ender=is_round_ender,
    )


def test_round_1_baseline_multiplier() -> None:
    """Round 1, tied 0-0, no round-ender, no streak break: ~1.06× baseline."""
    rounds = [RoundMeta(round_number=1, winner_side=Side.T, t_score_before=0, ct_score_before=0)]
    out = _apply_context_weights([_highlight(round_number=1)], rounds)
    assert len(out) == 1
    # match_weight ≈ 1.0625, play_weight = 1.0 → multiplier ≈ 1.0625.
    assert math.isclose(out[0].context_multiplier, 1.0625, abs_tol=1e-4)


def test_late_tied_game_peak_multiplier() -> None:
    """Round 19, tied 9-9 going in, no round-ender: match_weight ≈ 2.1875.

    (At round 19 with score gap 0: 1.0 + max(0, 1.5) * (19/24) = 2.1875.)
    """
    rounds = [
        RoundMeta(round_number=19, winner_side=Side.T, t_score_before=9, ct_score_before=9)
    ]
    out = _apply_context_weights([_highlight(round_number=19)], rounds)
    assert math.isclose(out[0].context_multiplier, 2.1875, abs_tol=1e-3)


def test_round_ender_in_pistol_round_doubles_play_weight() -> None:
    """Round 13 ender, tied 6-6 → match_weight × play_weight(pistol-ender=2.0)."""
    rounds = [
        RoundMeta(round_number=13, winner_side=Side.T, t_score_before=6, ct_score_before=6)
    ]
    out = _apply_context_weights(
        [_highlight(round_number=13, is_round_ender=True, actor_side="T")],
        rounds,
    )
    # match_weight at round 13, gap 0 → 1.0 + 1.5 * (13/24) ≈ 1.8125
    # play_weight pistol-ender (round 13) → 2.0
    expected = 1.8125 * 2.0
    assert math.isclose(out[0].context_multiplier, expected, abs_tol=1e-3)


def test_streak_breaker_applies_1_2x() -> None:
    """T side lost rounds 5-7 then won round 8 → 1.2× streak bonus stacks."""
    rounds = [
        RoundMeta(round_number=1, winner_side=Side.T),
        RoundMeta(round_number=2, winner_side=Side.T),
        RoundMeta(round_number=3, winner_side=Side.T),
        RoundMeta(round_number=4, winner_side=Side.T),
        RoundMeta(round_number=5, winner_side=Side.CT),
        RoundMeta(round_number=6, winner_side=Side.CT),
        RoundMeta(round_number=7, winner_side=Side.CT),
        RoundMeta(round_number=8, winner_side=Side.T),
    ]
    from app.analysis.rounds.outcome import annotate_running_scores as _annotate_running_scores

    _annotate_running_scores(rounds)
    out = _apply_context_weights(
        [_highlight(round_number=8, is_round_ender=True, actor_side="T")],
        rounds,
    )
    # Round 8: t_before=4, ct_before=3, gap=1.
    # match_weight = 1.0 + max(0, 1.5 - 1/4) * (8/24) = 1.0 + 1.25 * 0.333 ≈ 1.4167.
    # play_weight = 1.5 (regular round-ender) * 1.2 (streak break) = 1.8.
    expected = 1.4166667 * 1.8
    assert math.isclose(out[0].context_multiplier, expected, abs_tol=1e-3)


def test_no_round_meta_leaves_multiplier_unchanged() -> None:
    """Defensive: a highlight referencing a round outside the rounds list
    keeps the default multiplier of 1.0 rather than crashing."""
    out = _apply_context_weights([_highlight(round_number=99)], rounds=[])
    assert len(out) == 1
    assert out[0].context_multiplier == 1.0
