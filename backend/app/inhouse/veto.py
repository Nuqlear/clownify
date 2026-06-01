"""Pure map-selection maths for inhouse veto / vote.

Two web-based selection modes resolve a lobby's map before launch:

  * ``veto`` — teams alternate banning. The lower-average-rating team bans
    first (seeded coin-flip on an exact tie); each ban step is decided by
    that team's five players voting, and the most-voted map is removed.
    Steps repeat until one map remains.
  * ``vote`` — all ten rostered players vote one map to play; the most-voted
    map wins.

Both modes share one tally rule (``resolve_step``): most votes wins; ties
break by the *sum of voters' inhouse ratings*; a final tie breaks on the
lexicographically smallest map slug. Determinism matters for the same
reasons as ``balance.py`` — admin re-runs and tests must be replayable —
so the "coin-flip" is a stable seeded choice, not ``random``.

Pure functions; no I/O, no DB.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping

TEAM_A = "team_a"
TEAM_B = "team_b"


def _avg(steam_ids: list[int], ratings: Mapping[int, float], default_rating: float) -> float:
    if not steam_ids:
        return float(default_rating)
    return sum(ratings.get(s, default_rating) for s in steam_ids) / len(steam_ids)


def decide_first_ban_team(
    team_a_ids: list[int],
    team_b_ids: list[int],
    ratings: Mapping[int, float],
    *,
    default_rating: float,
    coin_seed: object,
) -> str:
    """Which team takes the first veto ban — lower average rating first.

    On an exact average tie, a deterministic seeded coin-flip decides
    (``coin_seed`` is hashed, so the same lobby always flips the same way
    and tests are reproducible). Returns ``"team_a"`` or ``"team_b"``.
    """
    avg_a = _avg(team_a_ids, ratings, default_rating)
    avg_b = _avg(team_b_ids, ratings, default_rating)
    if avg_a < avg_b:
        return TEAM_A
    if avg_b < avg_a:
        return TEAM_B
    digest = hashlib.sha256(str(coin_seed).encode("utf-8")).digest()
    return TEAM_A if digest[0] % 2 == 0 else TEAM_B


def current_turn_team(first_ban_team: str, step: int) -> str:
    """Team to ban on a 0-based step. Even steps → first team, odd → other.

    With 7 maps the ban sequence is A,B,A,B,A,B (6 steps) when ``team_a``
    bans first.
    """
    other = TEAM_B if first_ban_team == TEAM_A else TEAM_A
    return first_ban_team if step % 2 == 0 else other


def eligible_voters(
    mode: str,
    *,
    step: int,
    team_a_ids: list[int],
    team_b_ids: list[int],
    first_ban_team: str | None,
) -> set[int]:
    """SteamIDs allowed to vote in the current step.

    ``vote`` → all ten. ``veto`` → only the team whose turn it is.
    ``direct`` (or anything else) → empty (no one votes).
    """
    if mode == "vote":
        return set(team_a_ids) | set(team_b_ids)
    if mode == "veto":
        team = current_turn_team(first_ban_team or TEAM_A, step)
        return set(team_a_ids) if team == TEAM_A else set(team_b_ids)
    return set()


def resolve_step(
    candidates: list[str],
    votes: list[tuple[int, str]],
    ratings: Mapping[int, float],
    *,
    default_rating: float,
) -> str:
    """Pick the winning map of a step from the votes cast.

    ``candidates`` is the set of maps still in play (votes for anything
    outside it are ignored). Most votes wins; ties break by the higher sum
    of voters' inhouse ratings; a remaining tie breaks on the
    lexicographically smallest slug. With no applicable votes (e.g. an
    admin force-ends a step nobody voted in), the lex-smallest candidate is
    chosen so resolution never deadlocks.
    """
    if not candidates:
        raise ValueError("resolve_step requires at least one candidate map")
    cand = set(candidates)
    voters_by_map: dict[str, list[int]] = {}
    for steam_id, map_name in votes:
        if map_name in cand:
            voters_by_map.setdefault(map_name, []).append(steam_id)

    if not voters_by_map:
        return min(candidates)

    best_map: str | None = None
    best_key: tuple[int, float] | None = None
    # Iterate slugs in ascending order so that on an equal (count,
    # rating_sum) key the lexicographically smallest map is retained
    # (strict ``>`` keeps the first seen).
    for map_name in sorted(voters_by_map):
        voters = voters_by_map[map_name]
        rating_sum = sum(ratings.get(s, default_rating) for s in voters)
        key = (len(voters), rating_sum)
        if best_key is None or key > best_key:
            best_key = key
            best_map = map_name
    assert best_map is not None
    return best_map


def total_ban_steps(num_maps: int) -> int:
    """Veto ban count to leave exactly one map standing."""
    return max(0, num_maps - 1)


__all__ = [
    "TEAM_A",
    "TEAM_B",
    "decide_first_ban_team",
    "current_turn_team",
    "eligible_voters",
    "resolve_step",
    "total_ban_steps",
]
