"""Pure unit tests for the inhouse clown / mvp award resolution (no DB).

Two gates: ``min_total_votes`` is a per-category quorum (votes cast for the
game) and ``min_winner_votes`` floors the leader's own count. Both default to
3 / 2 here; setting both to 1 disables the gating.
"""

from __future__ import annotations

from app.inhouse import awards

DEFAULT = 1000
MIN_TOTAL = 3
MIN_WINNER = 2


def _resolve(
    votes: list[tuple[int, int]],
    ratings: dict[int, int] | None = None,
    *,
    min_total: int = MIN_TOTAL,
    min_winner: int = MIN_WINNER,
) -> int | None:
    return awards.resolve_award(
        votes,
        ratings or {},
        default_rating=DEFAULT,
        min_total_votes=min_total,
        min_winner_votes=min_winner,
    )


def test_below_quorum_awards_nobody() -> None:
    # Only 2 votes cast — under the 3-vote quorum.
    assert _resolve([(1, 7), (2, 7)]) is None


def test_no_votes_awards_nobody() -> None:
    assert _resolve([]) is None


def test_quorum_met_clear_winner() -> None:
    # 3 votes; 7 leads with 2 (>= winner floor).
    assert _resolve([(1, 7), (2, 7), (3, 8)]) == 7


def test_quorum_met_but_no_winner_floor() -> None:
    # 1-1-1: quorum met (3) but leader has only 1 (< 2) → nobody crowned.
    assert _resolve([(1, 7), (2, 8), (3, 9)]) is None


def test_clear_winner() -> None:
    assert _resolve([(1, 7), (2, 7), (3, 7), (4, 8)]) == 7


def test_tie_broken_by_voter_rating_sum() -> None:
    # 7 and 8 each get 3 votes (>= floor). 8's voters higher-rated → 8.
    votes = [(1, 7), (2, 7), (3, 7), (4, 8), (5, 8), (6, 8)]
    ratings = {1: 1000, 2: 1000, 3: 1000, 4: 1500, 5: 1500, 6: 1500}
    assert _resolve(votes, ratings) == 8
    ratings_flipped = {1: 1500, 2: 1500, 3: 1500, 4: 1000, 5: 1000, 6: 1000}
    assert _resolve(votes, ratings_flipped) == 7


def test_tie_uses_default_rating_for_unknown_voters() -> None:
    votes = [(1, 7), (2, 7), (3, 7), (4, 8), (5, 8), (6, 8)]
    ratings = {4: 1200}  # 8's voters sum higher (3200 vs 3000)
    assert _resolve(votes, ratings) == 8


def test_full_tie_breaks_on_smallest_target_steam_id() -> None:
    votes = [(1, 99), (2, 99), (3, 99), (4, 11), (5, 11), (6, 11)]
    assert _resolve(votes) == 11


def test_thresholds_relaxed_to_one_lets_a_single_vote_win() -> None:
    # The "testing" config: both gates at 1 → one vote crowns.
    assert _resolve([(1, 7)], min_total=1, min_winner=1) == 7
    # And a 1-1-1 split then crowns the smallest target id.
    assert _resolve([(1, 7), (2, 8), (3, 9)], min_total=1, min_winner=1) == 7


def test_resolve_awards_handles_both_categories() -> None:
    result = awards.resolve_awards(
        {
            "clown": [(1, 7), (2, 7), (3, 8)],  # quorum + floor met → 7
            "mvp": [(1, 8), (2, 8)],  # under quorum → none
        },
        {},
        default_rating=DEFAULT,
        min_total_votes=MIN_TOTAL,
        min_winner_votes=MIN_WINNER,
    )
    assert result == {"clown": 7, "mvp": None}
