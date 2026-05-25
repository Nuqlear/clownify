"""Pure resolution of an inhouse match's clown / mvp awards from votes.

After an inhouse match, participants vote for one "clown" and one "mvp"
(see ``app.models.inhouse_match_vote``). The awarded player for each
category is *derived* from the votes, never stored, so it recomputes live
as votes change.

The tally rule mirrors ``veto.resolve_step`` so the whole inhouse feature
breaks ties one way: **most votes wins; a tie breaks on the higher sum of
the voters' inhouse ratings; a remaining tie breaks on the smallest target
steam_id** (deterministic — admin re-runs and tests stay replayable).

Two thresholds gate a crown:
  * ``min_total_votes`` — a per-game quorum on the whole category (at least
    this many votes must be cast before anyone is crowned).
  * ``min_winner_votes`` — a floor on the leader's own count, so a thin
    plurality (e.g. a 1-1-1 split) crowns nobody.

Set both to 1 to disable the gating (a single vote then crowns).

Pure functions; no I/O, no DB.
"""

from __future__ import annotations


def resolve_award(
    votes: list[tuple[int, int]],
    ratings: dict[int, int],
    *,
    default_rating: int,
    min_total_votes: int,
    min_winner_votes: int,
) -> int | None:
    """Winning target steam_id for one category, or ``None``.

    ``votes`` is ``[(voter_steam_id, target_steam_id), ...]`` (one per voter,
    enforced upstream). ``ratings`` maps a voter steam_id to their current
    inhouse rating; voters absent from it count as ``default_rating``.

    A winner is returned only when both gates pass: the category has at least
    ``min_total_votes`` total votes, and the leader has at least
    ``min_winner_votes``. Among contenders, most votes wins; ties break on the
    higher sum of voters' ratings, then on the smallest target steam_id.
    """
    if len(votes) < min_total_votes:
        return None

    voters_by_target: dict[int, list[int]] = {}
    for voter, target in votes:
        voters_by_target.setdefault(target, []).append(voter)
    if not voters_by_target:
        return None

    best_target: int | None = None
    best_key: tuple[int, int] | None = None
    # Iterate targets in ascending order so that on an equal (count,
    # rating_sum) key the smallest steam_id is retained (strict ``>`` keeps
    # the first seen).
    for target in sorted(voters_by_target):
        voters = voters_by_target[target]
        rating_sum = sum(ratings.get(s, default_rating) for s in voters)
        key = (len(voters), rating_sum)
        if best_key is None or key > best_key:
            best_key = key
            best_target = target

    assert best_target is not None and best_key is not None
    if best_key[0] < min_winner_votes:
        return None
    return best_target


def resolve_awards(
    votes_by_category: dict[str, list[tuple[int, int]]],
    ratings: dict[int, int],
    *,
    default_rating: int,
    min_total_votes: int,
    min_winner_votes: int,
) -> dict[str, int | None]:
    """Resolve every category in ``votes_by_category`` to a winner or ``None``.

    Each category resolves independently via :func:`resolve_award`.
    """
    return {
        category: resolve_award(
            votes,
            ratings,
            default_rating=default_rating,
            min_total_votes=min_total_votes,
            min_winner_votes=min_winner_votes,
        )
        for category, votes in votes_by_category.items()
    }
