"""Pure unit tests for the inhouse auto-balancer (no DB).

Covers the ``elo`` path (``balance_teams`` on raw ratings) and the
``composite`` path (``composite_skill`` blending ELO with inhouse HLTV).
"""

from __future__ import annotations

import pytest

from app.inhouse.balance import DEFAULT_RATING, balance_teams, composite_skill

TEN = list(range(1, 11))


def test_balance_teams_minimises_rating_delta() -> None:
    # 1100,1100 vs the rest at 900: the optimal split pairs the two 1100s
    # with low seats so each side sums equally.
    ratings = {1: 1100, 2: 1100, **{s: 900 for s in range(3, 11)}}
    team_a, team_b = balance_teams(TEN, ratings, default_rating=DEFAULT_RATING)
    sum_a = sum(ratings[p] for p in team_a)
    sum_b = sum(ratings[p] for p in team_b)
    assert sum_a == sum_b  # 5400 each — a perfect split exists


def test_balance_teams_is_deterministic_and_partitions_all_ten() -> None:
    ratings = {s: 1000 + s for s in TEN}
    a1, b1 = balance_teams(TEN, ratings)
    a2, b2 = balance_teams(list(reversed(TEN)), ratings)
    assert (a1, b1) == (a2, b2)  # input order does not matter
    assert sorted(a1 + b1) == TEN
    assert len(a1) == len(b1) == 5


def test_balance_teams_accepts_float_scores() -> None:
    scores = {s: 1000.0 + s * 0.5 for s in TEN}
    team_a, team_b = balance_teams(TEN, scores)
    assert sorted(team_a + team_b) == TEN


def test_balance_teams_missing_player_uses_default() -> None:
    # Only one rated player; everyone else falls back to default. The
    # rated 2000 seat ends up alone-ish, balanced against four defaults.
    team_a, team_b = balance_teams(TEN, {1: 2000}, default_rating=1000)
    assert sorted(team_a + team_b) == TEN


def test_balance_teams_rejects_wrong_count() -> None:
    with pytest.raises(ValueError):
        balance_teams([1, 2, 3], {})
    with pytest.raises(ValueError):
        balance_teams([1, 1, 2, 3, 4, 5, 6, 7, 8, 9], {})  # not distinct


def test_composite_pure_elo_weight_reproduces_ratings() -> None:
    # weight_hltv=0 → composite must equal the raw ELO ratings exactly,
    # because the z→rating mapping is scaled by std_elo.
    ratings = {s: 800 + 100 * s for s in TEN}
    skill = composite_skill(TEN, ratings, {}, weight_elo=1.0, weight_hltv=0.0)
    for s in TEN:
        assert skill[s] == pytest.approx(ratings[s])


def test_composite_missing_hltv_falls_back_to_elo_neutral() -> None:
    # Two players have no HLTV sample; with everyone else's HLTV equal,
    # there's no HLTV spread → composite collapses to ELO.
    ratings = {s: 1000 + 10 * s for s in TEN}
    hltv = {s: 1.0 for s in TEN if s not in (1, 2)}  # all equal → std 0
    skill = composite_skill(TEN, ratings, hltv, weight_elo=0.6, weight_hltv=0.4)
    for s in TEN:
        assert skill[s] == pytest.approx(float(ratings[s]))


def test_composite_hltv_breaks_flat_elo_ties() -> None:
    # Everyone at base ELO (fresh season) → ELO can't differentiate, but
    # HLTV form can. The high-HLTV player must rank strictly above the low.
    ratings = {s: 1000 for s in TEN}
    hltv = {s: 1.0 for s in TEN}
    hltv[1] = 1.5  # carry
    hltv[2] = 0.6  # passenger
    skill = composite_skill(TEN, ratings, hltv, weight_elo=0.6, weight_hltv=0.4)
    assert skill[1] > skill[2]
    # The flat-ELO majority sit between the two outliers.
    assert skill[2] < skill[3] < skill[1]


def test_composite_corrects_high_elo_low_impact_player() -> None:
    # A high-ELO seat-warmer (low HLTV) should be valued below a mid-ELO
    # fragger (high HLTV) once form is blended in at 60/40.
    ratings = {1: 1400, 2: 1100, **{s: 1000 for s in range(3, 11)}}
    hltv = {1: 0.7, 2: 1.4, **{s: 1.0 for s in range(3, 11)}}
    skill = composite_skill(TEN, ratings, hltv, weight_elo=0.6, weight_hltv=0.4)
    assert skill[2] > skill[1]


def test_composite_feeds_balance_teams() -> None:
    ratings = {s: 1000 + 5 * s for s in TEN}
    hltv = {s: 1.0 + 0.01 * s for s in TEN}
    skill = composite_skill(TEN, ratings, hltv)
    team_a, team_b = balance_teams(TEN, skill)
    assert sorted(team_a + team_b) == TEN
    assert len(team_a) == len(team_b) == 5
