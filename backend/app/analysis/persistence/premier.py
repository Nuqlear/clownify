"""Premier rating resolution + team-identity score math.

Real domain logic, not table I/O — the demo carries pre-match rating
plus three candidate post-match values; the actual one depends on the
team's real outcome with halftime + OT side flips applied.
"""

from __future__ import annotations

from app.analysis.core.side import is_round_flipped
from app.analysis.parsing.premier import PremierRatingProbe
from app.analysis.rounds.round_meta import RoundMeta


def resolve_premier_rating(
    probe: PremierRatingProbe | None,
    side_start: str | None,
    team_t_score: int,
    team_ct_score: int,
) -> tuple[int | None, int | None]:
    """Pick the predicted post-match rating matching this player's outcome."""
    if probe is None:
        return None, None
    if side_start == "T":
        own, opp = team_t_score, team_ct_score
    elif side_start == "CT":
        own, opp = team_ct_score, team_t_score
    else:
        # Unknown starting side — we still know the pre-match rating but
        # can't pick the right predicted bucket.
        return probe.rating_before, None
    if own > opp:
        return probe.rating_before, probe.predicted_win
    if own < opp:
        return probe.rating_before, probe.predicted_loss
    return probe.rating_before, probe.predicted_tie


def compute_team_identity_scores(rounds: list[RoundMeta]) -> tuple[int, int]:
    """Walk rounds with MR12 halftime + OT swap logic; return (team_t, team_ct).

    "Team T" identity = the squad that started on T. After halftime they're
    on CT; a CT-side round win counts for team T.
    """
    team_t = 0
    team_ct = 0
    for r in rounds:
        if r.winner_side not in ("T", "CT"):
            continue
        flipped = is_round_flipped(r.round_number)
        team_t_won = r.winner_side == ("CT" if flipped else "T")
        if team_t_won:
            team_t += 1
        else:
            team_ct += 1
    return team_t, team_ct


def team_score_for_side(
    side_start: str | None,
    team_t_score: int,
    team_ct_score: int,
) -> int | None:
    if side_start == "T":
        return team_t_score
    if side_start == "CT":
        return team_ct_score
    return None


# Aliases preserving the legacy underscore names for the
# persistence/__init__.py callers.
_resolve_premier_rating = resolve_premier_rating
_compute_team_identity_scores = compute_team_identity_scores
_team_score_for_side = team_score_for_side


__all__ = [
    "_compute_team_identity_scores",
    "_resolve_premier_rating",
    "_team_score_for_side",
    "compute_team_identity_scores",
    "resolve_premier_rating",
    "team_score_for_side",
]
