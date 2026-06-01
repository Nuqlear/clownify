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

import statistics
from collections.abc import Mapping
from itertools import combinations

DEFAULT_RATING = 1000

# Default composite weights (design: 60% ELO / 40% HLTV). The route reads the
# tunable values from settings; these are the fallbacks for direct callers.
DEFAULT_WEIGHT_ELO = 0.6
DEFAULT_WEIGHT_HLTV = 0.4

# Spread (in ELO points) used to map the combined z-score back onto the ELO
# scale when the ten players have *no* ELO spread of their own (e.g. a fresh
# season where everyone still sits at the base rating). It only affects the
# magnitude of the displayed composite numbers, never which partition wins —
# the brute force argmin is invariant to a uniform positive scale and an
# additive constant — so its exact value is cosmetic. ~150 reads like a
# plausible inhouse rating range.
COMPOSITE_FALLBACK_SPREAD = 150.0


def composite_skill(
    player_ids: list[int],
    ratings: Mapping[int, float],
    hltv: Mapping[int, float],
    *,
    default_rating: float = DEFAULT_RATING,
    weight_elo: float = DEFAULT_WEIGHT_ELO,
    weight_hltv: float = DEFAULT_WEIGHT_HLTV,
) -> dict[int, float]:
    """Blend inhouse ELO with average inhouse HLTV rating into one skill number.

    Pure ELO is blind to the frag-impact of a player: a high-ELO seat-warmer
    and a low-ELO carry both balance at face value. This folds in each
    player's average HLTV rating so the auto-balancer sees *form*, not just
    standing.

    Each signal is z-scored across the ten given players (so the
    incompatible scales — ELO ~800-1600, HLTV ~0.5-1.5 — become comparable),
    recombined with the configured weights, then mapped back onto the ELO
    scale (``mean_elo + scale * z_combined``) so the result reads like a
    rating for display and feeds ``balance_teams`` unchanged.

    Players missing an HLTV sample (no parsed inhouse matches yet) get
    ``z_hltv = 0`` — league-average — so they fall back to pure ELO rather
    than being penalised for absent data. When fewer than two players have
    HLTV data the whole HLTV term is dropped (no meaningful spread to
    normalise against), and with ``weight_hltv = 0`` / pure-ELO weights the
    function reproduces the raw ELO ratings exactly.

    Returns ``{steam_id: composite_skill}`` for every player in
    ``player_ids``; pass it straight to :func:`balance_teams`.
    """
    elos = [float(ratings.get(p, default_rating)) for p in player_ids]
    mean_elo = statistics.fmean(elos)
    std_elo = statistics.pstdev(elos) if len(elos) > 1 else 0.0

    # HLTV stats computed only over players that actually have a sample;
    # absent players land at z = 0 (regress toward the mean — "unknown
    # form"). The term is "active" only when there are ≥2 samples with real
    # spread and it carries weight; otherwise we drop it entirely and put
    # full weight on ELO so the composite reproduces the raw ratings.
    hltv_vals = [hltv[p] for p in player_ids if p in hltv]
    if len(hltv_vals) >= 2:
        mean_hltv = statistics.fmean(hltv_vals)
        std_hltv = statistics.pstdev(hltv_vals)
    else:
        mean_hltv = 0.0
        std_hltv = 0.0
    hltv_active = weight_hltv > 0 and len(hltv_vals) >= 2 and std_hltv > 0

    # Renormalise by the weight of the signals actually in play so the
    # composite stays on the ELO scale regardless of the absolute weights:
    # with only ELO active, ``z_combined`` collapses to ``z_elo`` and the
    # mapping below returns the untouched rating.
    denom = weight_elo + (weight_hltv if hltv_active else 0.0)
    if denom <= 0:
        denom = 1.0  # both weights zero → degenerate; avoid div-by-zero

    # Scale that maps the combined z-score back to ELO points. Using std_elo
    # makes a pure-ELO blend reproduce ELO exactly; the fallback keeps the
    # composite expressive when ELO is flat (fresh season) but HLTV still
    # differentiates. It only sets the magnitude of the displayed numbers,
    # never which partition wins (argmin is scale-invariant).
    scale = std_elo if std_elo > 0 else COMPOSITE_FALLBACK_SPREAD

    out: dict[int, float] = {}
    for sid in player_ids:
        elo = float(ratings.get(sid, default_rating))
        z_elo = (elo - mean_elo) / std_elo if std_elo > 0 else 0.0
        if hltv_active and sid in hltv:
            z_hltv = (hltv[sid] - mean_hltv) / std_hltv
        else:
            z_hltv = 0.0
        z_combined = (weight_elo * z_elo + weight_hltv * z_hltv) / denom
        out[sid] = mean_elo + scale * z_combined
    return out


def balance_teams(
    player_ids: list[int],
    ratings: Mapping[int, float],
    *,
    default_rating: float = DEFAULT_RATING,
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

    def r(sid: int) -> float:
        return ratings.get(sid, default_rating)

    best: tuple[list[int], list[int]] | None = None
    best_key: tuple[float, tuple[int, ...], tuple[int, ...]] | None = None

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


__all__ = [
    "balance_teams",
    "composite_skill",
    "DEFAULT_RATING",
    "DEFAULT_WEIGHT_ELO",
    "DEFAULT_WEIGHT_HLTV",
]
