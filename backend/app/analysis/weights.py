"""Context-weight functions for highlight scoring.

The final ``significance_score`` of a highlight is::

    significance_score = round(base_score * match_weight * play_weight)

``base_score`` is a per-type constant (see ``app.analysis.highlights``).
``match_weight`` and ``play_weight`` are computed here.

* ``match_weight`` is **round-scope** — "does this round matter to the
  match?" — driven by round number and score gap. Same value for every
  event in the same round.
* ``play_weight`` is **event-scope** — "does this specific event matter
  within the round?" — driven by round-ending, pistol-round flag,
  losing-streak break. Varies per event in the same round.

Both are floats; their product is persisted as ``context_multiplier`` so the
feed can re-rank without re-detection.
"""

from __future__ import annotations

from app.analysis.round_meta import RoundMeta

# Round numbers where pistol-buy economy applies (regulation + OT openers).
PISTOL_ROUND_NUMBERS: frozenset[int] = frozenset({1, 13, 25, 31})

# Streak length (in losing rounds) at which a win counts as a streak break
# for the 1.2x play_weight bonus and the ``streak_breaker`` detector.
STREAK_BREAKER_THRESHOLD: int = 2

# Hard ceiling so a round-1 fluke can't dominate; tune from real data once
# the corpus is large enough.
MATCH_WEIGHT_CAP: float = 3.0


def match_weight(
    round_number: int,
    t_score_before: int,
    ct_score_before: int,
) -> float:
    """How much does THIS ROUND matter to the MATCH.

    Two factors:
      * ``round_number / 24`` — late rounds count more.
      * ``max(0, 1.5 - |score_diff| / 4)`` — closer games count more. A gap
        of 6 or more zeroes this out, so a stomp round produces 1.0 even
        late in the match.

    Result is clamped to [1.0, MATCH_WEIGHT_CAP].
    """
    score_diff = abs(t_score_before - ct_score_before)
    closeness = max(0.0, 1.5 - score_diff / 4.0)
    late = round_number / 24.0
    raw = 1.0 + closeness * late
    if raw > MATCH_WEIGHT_CAP:
        return MATCH_WEIGHT_CAP
    return raw


def play_weight(
    round_meta: RoundMeta,
    *,
    is_round_ender: bool,
    actor_streak_broken: bool,
) -> float:
    """How much does THIS EVENT matter within the round.

    Composes from three independent factors:
      * Round-ender bonus: ``1.5x`` if this event ended the round.
      * Pistol-round bonus: ``2.0x`` if it ended a pistol round. (Replaces
        the 1.5x round-ender bonus, not multiplied on top.)
      * Streak-breaker bonus: ``1.2x`` if the actor's team had a 2+ round
        losing streak going into this round. Stacks multiplicatively.

    ``is_round_ender`` and ``actor_streak_broken`` are passed in because the
    caller knows the per-event context (e.g. whether a specific kill brought
    enemies-alive to 0; whether the actor's team's prior-round outcomes
    constitute a streak).
    """
    base = 1.0
    if is_round_ender:
        if round_meta.round_number in PISTOL_ROUND_NUMBERS:
            base = 2.0
        else:
            base = 1.5
    if actor_streak_broken:
        base *= 1.2
    return base


def team_losing_streak(
    rounds: list[RoundMeta],
    team_side: str,
    up_to_round: int,
) -> int:
    """Length of the team's losing streak going INTO ``up_to_round``.

    Walks backwards from ``up_to_round - 1`` and counts consecutive rounds
    where ``winner_side`` was the *opponent* of ``team_side``. A None winner
    or a draw round breaks the streak.

    ``team_side`` must be ``"T"`` or ``"CT"``.
    """
    if team_side not in ("T", "CT"):
        raise ValueError(f"team_side must be 'T' or 'CT', got {team_side!r}")
    opponent = "CT" if team_side == "T" else "T"
    by_num = {r.round_number: r for r in rounds}
    streak = 0
    for n in range(up_to_round - 1, 0, -1):
        r = by_num.get(n)
        if r is None or r.winner_side != opponent:
            break
        streak += 1
    return streak


__all__ = [
    "MATCH_WEIGHT_CAP",
    "PISTOL_ROUND_NUMBERS",
    "STREAK_BREAKER_THRESHOLD",
    "match_weight",
    "play_weight",
    "team_losing_streak",
]
