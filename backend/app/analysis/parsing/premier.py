"""Lightweight demoparser2 probes for match-type classification + Premier rating.

Both functions parse a single tick (1024) — orders of magnitude cheaper
than a full awpy parse. The parser-worker calls ``read_match_type``
before deciding whether to commit to the heavy parse path; the
persistence layer calls ``read_premier_ratings`` once the match is
confirmed as Premier.
"""

from __future__ import annotations

from typing import NamedTuple

from app.analysis.core.values import RANK_TYPE_TO_MATCH_TYPE, MatchType


def read_match_type(path: str) -> MatchType | None:
    """Classify a downloaded demo as Premier / Competitive / Wingman.

    Reads one tick of ``CCSPlayerController.m_iCompetitiveRankType``. The
    rank-type integer is set per-player at the queue level the match was
    played in:

      11 → Premier (CS Rating)
      12 → Competitive (skill groups 0–18)
       7 → Wingman
       other / missing → unknown

    Returns ``MatchType.PREMIER / COMPETITIVE / WINGMAN / UNKNOWN`` or
    ``None`` if the demo file can't be parsed at all.
    """
    from demoparser2 import DemoParser

    try:
        parser = DemoParser(path)
        # Tick 1024 is past warmup but well before any natural end. Players
        # join the controller entity at match start; rank_type is set as
        # soon as the match is reserved.
        df = parser.parse_ticks(
            ["CCSPlayerController.m_iCompetitiveRankType"],
            ticks=[1024],
        )
    except BaseException as e:  # noqa: BLE001
        # demoparser2 surfaces malformed/empty demos as ``pyo3_runtime.
        # PanicException`` which subclasses BaseException, not Exception.
        # Keep KeyboardInterrupt / SystemExit propagating.
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        return None
    if df is None or df.empty:
        return None
    col = "CCSPlayerController.m_iCompetitiveRankType"
    if col not in df.columns:
        return None
    values = df[col].dropna()
    if values.empty:
        return None
    # All 10 players in a single match share the same rank_type; use mode
    # to ride out any single-player oddities (e.g. private profile).
    rank_type = int(values.mode().iloc[0])
    return RANK_TYPE_TO_MATCH_TYPE.get(rank_type, MatchType.UNKNOWN)


class PremierRatingProbe(NamedTuple):
    """Per-player Premier rating snapshot pulled from one demo tick.

    The demo carries the pre-match value plus three candidate post-match
    values (one per possible outcome). The actual post-match rating is
    whichever ``predicted_*`` matches the team's actual outcome; resolution
    happens in the persistence layer where round meta and starting side
    are available.
    """

    rating_before: int | None
    predicted_win: int | None
    predicted_loss: int | None
    predicted_tie: int | None


def read_premier_ratings(path: str) -> dict[int, PremierRatingProbe]:
    """Read per-player Premier rating + predicted post-match deltas.

    Returns ``{steam_id: PremierRatingProbe}`` for every player whose
    ``m_iCompetitiveRanking`` came back as a positive integer. Empty dict
    on parse failure, when the demo isn't Premier (columns 0 or missing),
    or when CS2 has renamed the underlying properties.

    CS2 sets ``CCSPlayerController.m_iCompetitiveRanking`` and the three
    ``..._RankingPredicted_{Win,Loss,Tie}`` companions per player as soon
    as the match is reserved; values stay constant for the whole demo.
    """
    from demoparser2 import DemoParser

    cols = (
        "CCSPlayerController.m_iCompetitiveRanking",
        "CCSPlayerController.m_iCompetitiveRankingPredicted_Win",
        "CCSPlayerController.m_iCompetitiveRankingPredicted_Loss",
        "CCSPlayerController.m_iCompetitiveRankingPredicted_Tie",
    )
    try:
        parser = DemoParser(path)
        df = parser.parse_ticks(list(cols), ticks=[1024])
    except BaseException as e:  # noqa: BLE001 — demoparser2 panics aren't Exception
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        return {}
    if df is None or df.empty:
        return {}
    if "steamid" not in df.columns or not all(c in df.columns for c in cols):
        return {}

    def _coerce(val: object) -> int | None:
        # NaN, None, non-numeric, and 0 (CS2's "no rating yet" sentinel) all
        # collapse to None so a missing rating doesn't masquerade as 0.
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None
        try:
            n = int(val)
        except (ValueError, OverflowError):  # float('nan'), float('inf')
            return None
        return n if n > 0 else None

    # Column-wise iteration on purpose: iterrows() upcasts every value in
    # a row to one common dtype, so a float NaN in the ranking column would
    # collapse steamid to float64 and shave the bottom bits off the 64-bit ID.
    sids = df["steamid"].tolist()
    befores = df[cols[0]].tolist()
    wins = df[cols[1]].tolist()
    losses = df[cols[2]].tolist()
    ties = df[cols[3]].tolist()
    out: dict[int, PremierRatingProbe] = {}
    for i, sid in enumerate(sids):
        if sid is None:
            continue
        try:
            steam_id = int(sid)
        except (TypeError, ValueError):
            continue
        probe = PremierRatingProbe(
            rating_before=_coerce(befores[i]),
            predicted_win=_coerce(wins[i]),
            predicted_loss=_coerce(losses[i]),
            predicted_tie=_coerce(ties[i]),
        )
        if any(v is not None for v in probe):
            out[steam_id] = probe
    return out


__all__ = ["PremierRatingProbe", "read_match_type", "read_premier_ratings"]
