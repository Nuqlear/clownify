"""Per-match ELO maths for the inhouse league.

Pure functions — no DB, no state. The caller hands in the ten current
ratings + the side that each player started on + the final scores, and
gets back a per-player rating delta. Persistence (history rows + the
``player_inhouse_rating`` upsert) lives in ``app/services/rating_service.py``.

Design D8 (score-margin scaling):

* ``team_rating(T) = mean(player_rating[i] for i in T)``
* ``expected_A = 1 / (1 + 10 ** ((rating_B - rating_A) / 400))``
* ``actual_A = win_indicator + bounded_margin_bonus``
  * ``win_indicator`` ∈ {0.0, 0.5, 1.0}
  * ``bounded_margin_bonus = clamp((score_A - score_B) / 13, -0.25, 0.25)``
* ``delta_A = K * (actual_A - expected_A)``
* ``delta_B = -delta_A`` (zero-sum)

Each player on a team receives the team delta. Per-player carry of
individual performance (KDA/ADR/etc) is explicitly out of scope.
"""

from __future__ import annotations

from dataclasses import dataclass

MARGIN_DIVISOR = 13.0  # 13 rounds to clinch a half — scales blowouts naturally.
MARGIN_CLAMP = 0.25


@dataclass(frozen=True)
class TeamResult:
    """Inputs for one team's ELO update.

    Attributes
    ----------
    player_ratings:
        Snapshot of pre-match ratings, keyed by SteamID. Missing keys
        are not allowed — the caller is responsible for inserting the
        base rating before calling here.
    score:
        Final round count for this team (T-side + CT-side combined,
        i.e. the in-game scoreboard score).
    """

    player_ratings: dict[int, int]
    score: int

    @property
    def player_ids(self) -> list[int]:
        return list(self.player_ratings.keys())

    @property
    def average_rating(self) -> float:
        return sum(self.player_ratings.values()) / len(self.player_ratings)


def expected_score(rating_a: float, rating_b: float) -> float:
    """Standard ELO expected-score for team A vs team B.

    ``rating_a`` is the team-average pre-match rating for A; ``rating_b``
    likewise for B. Returned value is ∈ (0, 1).
    """
    return 1.0 / (1.0 + 10.0 ** ((rating_b - rating_a) / 400.0))


def _win_indicator(score_a: int, score_b: int) -> float:
    if score_a > score_b:
        return 1.0
    if score_a < score_b:
        return 0.0
    return 0.5


def _margin_bonus(score_a: int, score_b: int) -> float:
    raw = (score_a - score_b) / MARGIN_DIVISOR
    return max(-MARGIN_CLAMP, min(MARGIN_CLAMP, raw))


def compute_deltas(
    team_a: TeamResult,
    team_b: TeamResult,
    *,
    k_factor: int = 32,
) -> dict[int, int]:
    """Compute one integer rating delta per SteamID across both teams.

    Returns a dict mapping each SteamID to its signed rating delta
    (integers; rounded via ``round()``). The dict's union covers
    every player on both teams. Sum is guaranteed to be 0 (the team
    deltas are exact negatives before rounding; in pathological
    rounding cases the two team rounded sums may differ by 1 round-
    away-from-zero — see tests for the asymmetric case).
    """
    actual_a = _win_indicator(team_a.score, team_b.score) + _margin_bonus(
        team_a.score, team_b.score
    )
    expected_a = expected_score(team_a.average_rating, team_b.average_rating)
    delta_a = k_factor * (actual_a - expected_a)

    # Zero-sum: B's delta is the negation of A's, computed independently
    # to mirror the symmetric formula (same rounding behavior on each
    # side; signs reversed).
    delta_a_int = int(round(delta_a))
    delta_b_int = -delta_a_int

    out: dict[int, int] = {}
    for sid in team_a.player_ids:
        out[sid] = delta_a_int
    for sid in team_b.player_ids:
        out[sid] = delta_b_int
    return out


__all__ = [
    "TeamResult",
    "compute_deltas",
    "expected_score",
    "MARGIN_CLAMP",
    "MARGIN_DIVISOR",
]
