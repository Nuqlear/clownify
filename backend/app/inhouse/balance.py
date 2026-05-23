"""Team auto-balance for inhouse lobbies.

Given ten SteamIDs and a `(steam_id → rating)` mapping (active-season
ratings, defaulting to ``INHOUSE_ELO_BASE_RATING`` for players with no
row yet), partition them into two five-stacks minimising
``|sum(rating, team_a) - sum(rating, team_b)|``.

For ten players there are ``C(10,5) / 2 = 126`` distinct unordered
partitions; brute-force enumeration is trivial. Determinism matters
because the same input must always yield the same team assignment so
the lobby creation flow is replayable in tests and in admin re-runs of
the preview — design D7 specifies the tie-break:

    Total-order candidate partitions by the lexicographically smaller
    ascending-SteamID list of team A, then ascending-SteamID list of
    team B.

Pure functions; no I/O, no DB.
"""

from __future__ import annotations

from itertools import combinations

DEFAULT_RATING = 1000


def balance_teams(
    player_ids: list[int],
    ratings: dict[int, int],
    *,
    default_rating: int = DEFAULT_RATING,
) -> tuple[list[int], list[int]]:
    """Return ``(team_a, team_b)`` minimising rating-delta, then tie-broken.

    Inputs
    ------
    player_ids:
        Exactly 10 SteamIDs. Order in this list does not affect the
        output — the algorithm normalises every candidate to its
        ascending-SteamID form before comparison.
    ratings:
        Per-player rating snapshot (active-season). Missing keys fall
        back to ``default_rating``.

    Returns
    -------
    Two ascending-sorted SteamID lists. Team A is the
    lexicographically-smaller list under ascending-SteamID ordering
    (design D7).
    """
    if len(player_ids) != 10:
        raise ValueError(f"balance_teams requires exactly 10 players, got {len(player_ids)}")
    if len(set(player_ids)) != 10:
        raise ValueError("balance_teams requires 10 distinct SteamIDs")

    all_players = sorted(player_ids)
    player_set = set(all_players)

    def r(sid: int) -> int:
        return ratings.get(sid, default_rating)

    best: tuple[list[int], list[int]] | None = None
    best_key: tuple[int, tuple[int, ...], tuple[int, ...]] | None = None

    # Enumerate every 5-of-10 combo. For each combo C the partition is
    # (C, complement(C)). To avoid double-counting (C, ~C) and (~C, C)
    # as separate candidates, canonicalise each partition to (smaller,
    # larger) under ascending-SteamID lex order *before* indexing into
    # `seen`. This produces exactly 126 unique partitions.
    seen: set[tuple[tuple[int, ...], tuple[int, ...]]] = set()
    for combo in combinations(all_players, 5):
        team_x = sorted(combo)
        team_y = sorted(player_set - set(combo))
        # Canonical orientation: smaller-list-first (ascending lex).
        if tuple(team_x) < tuple(team_y):
            a, b = team_x, team_y
        else:
            a, b = team_y, team_x
        key = (tuple(a), tuple(b))
        if key in seen:
            continue
        seen.add(key)

        delta = abs(sum(r(p) for p in a) - sum(r(p) for p in b))
        # Tie-break key: smaller delta wins; on tie, lex-smaller team A,
        # then lex-smaller team B.
        candidate_key = (delta, tuple(a), tuple(b))
        if best_key is None or candidate_key < best_key:
            best_key = candidate_key
            best = (a, b)

    assert best is not None  # 10 players → 126 candidates → always set
    return best


__all__ = ["balance_teams", "DEFAULT_RATING"]
