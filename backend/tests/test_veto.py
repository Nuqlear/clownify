"""Pure unit tests for the inhouse veto / vote maths (no DB)."""

from __future__ import annotations

from app.inhouse import veto

A = [1, 2, 3, 4, 5]
B = [6, 7, 8, 9, 10]


def test_first_ban_lower_average_team_goes_first() -> None:
    ratings = {**{s: 1000 for s in A}, **{s: 1200 for s in B}}
    assert (
        veto.decide_first_ban_team(A, B, ratings, default_rating=1000, coin_seed="x") == "team_a"
    )
    # Roles swapped → the lower-rated roster (now B's ids) still bans first.
    ratings2 = {**{s: 1200 for s in A}, **{s: 1000 for s in B}}
    assert (
        veto.decide_first_ban_team(A, B, ratings2, default_rating=1000, coin_seed="x") == "team_b"
    )


def test_first_ban_tie_is_seeded_and_reproducible() -> None:
    # All default ratings → exact average tie → deterministic seeded flip.
    same_a = veto.decide_first_ban_team(A, B, {}, default_rating=1000, coin_seed="seed-1")
    same_b = veto.decide_first_ban_team(A, B, {}, default_rating=1000, coin_seed="seed-1")
    assert same_a == same_b
    # Across many seeds both outcomes appear (it's a real coin-flip, just stable).
    outcomes = {
        veto.decide_first_ban_team(A, B, {}, default_rating=1000, coin_seed=f"s{i}")
        for i in range(40)
    }
    assert outcomes == {"team_a", "team_b"}


def test_current_turn_alternates() -> None:
    assert veto.current_turn_team("team_a", 0) == "team_a"
    assert veto.current_turn_team("team_a", 1) == "team_b"
    assert veto.current_turn_team("team_a", 2) == "team_a"
    assert veto.current_turn_team("team_b", 0) == "team_b"
    assert veto.current_turn_team("team_b", 1) == "team_a"


def test_eligible_voters_vote_is_all_ten() -> None:
    assert veto.eligible_voters(
        "vote", step=0, team_a_ids=A, team_b_ids=B, first_ban_team=None
    ) == set(A) | set(B)


def test_eligible_voters_veto_is_current_team() -> None:
    assert (
        veto.eligible_voters("veto", step=0, team_a_ids=A, team_b_ids=B, first_ban_team="team_a")
        == set(A)
    )
    assert (
        veto.eligible_voters("veto", step=1, team_a_ids=A, team_b_ids=B, first_ban_team="team_a")
        == set(B)
    )


def test_resolve_step_most_votes_wins() -> None:
    votes = [(1, "de_nuke"), (2, "de_nuke"), (3, "de_dust2")]
    assert (
        veto.resolve_step(["de_nuke", "de_dust2", "de_mirage"], votes, {}, default_rating=1000)
        == "de_nuke"
    )


def test_resolve_step_tiebreak_by_rating_sum() -> None:
    # Both maps get 2 votes; de_nuke's voters carry the higher IHR sum.
    ratings = {1: 1000, 2: 1000, 3: 1400, 4: 1100}
    votes = [(1, "de_mirage"), (2, "de_mirage"), (3, "de_nuke"), (4, "de_nuke")]
    assert (
        veto.resolve_step(["de_mirage", "de_nuke"], votes, ratings, default_rating=1000)
        == "de_nuke"
    )


def test_resolve_step_full_tie_breaks_on_lexicographically_smallest() -> None:
    # 1 vote each, identical rating sums → smallest slug wins.
    votes = [(1, "de_nuke"), (2, "de_anubis")]
    assert (
        veto.resolve_step(["de_nuke", "de_anubis"], votes, {}, default_rating=1000) == "de_anubis"
    )


def test_resolve_step_ignores_votes_for_non_candidates() -> None:
    votes = [(1, "de_already_banned"), (2, "de_nuke")]
    assert (
        veto.resolve_step(["de_nuke", "de_dust2"], votes, {}, default_rating=1000) == "de_nuke"
    )


def test_resolve_step_no_votes_picks_lexicographically_smallest_candidate() -> None:
    assert (
        veto.resolve_step(["de_nuke", "de_anubis", "de_mirage"], [], {}, default_rating=1000)
        == "de_anubis"
    )


def test_total_ban_steps() -> None:
    assert veto.total_ban_steps(7) == 6
    assert veto.total_ban_steps(2) == 1
    assert veto.total_ban_steps(1) == 0
