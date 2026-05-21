"""Unit tests for ``app.analysis.weights``."""

from __future__ import annotations

import math

from app.analysis.core.side import Side
from app.analysis.rounds.round_meta import RoundMeta
from app.analysis.highlights.weights import (
    MATCH_WEIGHT_CAP,
    match_weight,
    play_weight,
    team_losing_streak,
)


# -------------------------------------------------------------- match_weight


def test_match_weight_round_one_is_near_baseline() -> None:
    # Round 1, tied 0-0: late factor is tiny (1/24), so almost 1.0.
    w = match_weight(round_number=1, t_score_before=0, ct_score_before=0)
    assert math.isclose(w, 1.0625, abs_tol=1e-4)


def test_match_weight_late_close_game_peaks() -> None:
    # Round 18, tied 9-9.
    w = match_weight(round_number=18, t_score_before=9, ct_score_before=9)
    assert math.isclose(w, 2.125, abs_tol=1e-4)


def test_match_weight_stomp_returns_baseline() -> None:
    # Round 18, 14-3 score: closeness factor zeroes out (gap 11 / 4 > 1.5).
    w = match_weight(round_number=18, t_score_before=14, ct_score_before=3)
    assert w == 1.0


def test_match_weight_capped_at_ceiling() -> None:
    # An impossibly tied OT round (won't actually occur but exercises the cap).
    w = match_weight(round_number=100, t_score_before=20, ct_score_before=20)
    assert w == MATCH_WEIGHT_CAP


def test_match_weight_symmetric_in_score() -> None:
    # Same gap from either side should produce the same weight.
    a = match_weight(round_number=15, t_score_before=7, ct_score_before=5)
    b = match_weight(round_number=15, t_score_before=5, ct_score_before=7)
    assert a == b


# --------------------------------------------------------------- play_weight


def test_play_weight_default_is_one() -> None:
    r = RoundMeta(round_number=4)
    assert play_weight(r, is_round_ender=False, actor_streak_broken=False) == 1.0


def test_play_weight_round_ender() -> None:
    r = RoundMeta(round_number=4)
    assert play_weight(r, is_round_ender=True, actor_streak_broken=False) == 1.5


def test_play_weight_pistol_round_ender_outranks_regular() -> None:
    r = RoundMeta(round_number=13)  # half-time pistol
    assert play_weight(r, is_round_ender=True, actor_streak_broken=False) == 2.0


def test_play_weight_streak_breaker_stacks_multiplicatively() -> None:
    r = RoundMeta(round_number=8)
    # Non-pistol round-ender + streak break: 1.5 * 1.2 = 1.8.
    assert math.isclose(
        play_weight(r, is_round_ender=True, actor_streak_broken=True),
        1.8,
        abs_tol=1e-6,
    )


def test_play_weight_streak_break_only() -> None:
    r = RoundMeta(round_number=8)
    assert math.isclose(
        play_weight(r, is_round_ender=False, actor_streak_broken=True),
        1.2,
        abs_tol=1e-6,
    )


# --------------------------------------------------------- team_losing_streak


def _r(n: int, side: str | None) -> RoundMeta:
    return RoundMeta(round_number=n, winner_side=Side(side) if side else None)


def test_team_losing_streak_three_consecutive_losses() -> None:
    rounds = [_r(1, "T"), _r(2, "T"), _r(3, "T"), _r(4, "CT")]
    # CT lost rounds 1-3, streak going into round 4 is 3.
    assert team_losing_streak(rounds, Side.CT, up_to_round=4) == 3


def test_team_losing_streak_broken_by_own_win() -> None:
    rounds = [_r(1, "T"), _r(2, "CT"), _r(3, "T"), _r(4, "T")]
    # CT won round 2, so the streak going into round 5 is just (3, 4) = 2.
    assert team_losing_streak(rounds, Side.CT, up_to_round=5) == 2


def test_team_losing_streak_broken_by_none_winner() -> None:
    rounds = [_r(1, "T"), _r(2, None), _r(3, "T")]
    # The None winner breaks the look-back chain.
    assert team_losing_streak(rounds, Side.CT, up_to_round=4) == 1


def test_team_losing_streak_round_one_is_zero() -> None:
    rounds = [_r(1, "T")]
    assert team_losing_streak(rounds, Side.CT, up_to_round=1) == 0
