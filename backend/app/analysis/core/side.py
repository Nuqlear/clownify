"""Side enum + MR12/OT side-swap helpers.

``Side`` is a ``StrEnum`` so its values compare equal to the raw ``"T"`` /
``"CT"`` strings stored in ``match_player.side_start`` — DB writes via
``.value`` and string comparisons in raw Polars filter expressions both
work without conversion.

``is_round_flipped`` / ``player_side_in_round`` codify the CS2 Premier
side-swap rules:

  * Regulation halves are 12 rounds (MR12). Sides swap once at halftime
    (after round 12).
  * Overtime is played in 6-round periods (two 3-round halves), starting
    at round 25. Teams DO NOT swap at the start of any OT period — they
    continue on the side they ended the previous period on (so there is
    no swap at regulation→OT1, nor at OT1→OT2, …). Sides swap only once
    per period, at that period's internal halftime (after R27, R33,
    R39, …). The naive "swap every 3 OT rounds" is WRONG: it spuriously
    swaps at OT-period boundaries (R30→R31), which flips side attribution
    — and the match winner — from the second overtime onward.

Both Python helpers and matching SQL expression builders live here so
analysis, services, and persistence all share one source of truth.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from sqlalchemy import and_, case, not_, or_
from sqlalchemy.sql.elements import ColumnElement

# Loose alias — call sites pass either bare ``ColumnElement`` or the
# ``InstrumentedAttribute`` an ORM model column resolves to. Mypy's
# SQLAlchemy stubs don't reconcile the two; widen instead of casting.
_SQLExpr = Any


class Side(StrEnum):
    T = "T"
    CT = "CT"

    @property
    def opposite(self) -> Side:
        return Side.CT if self is Side.T else Side.T


_T_ALIASES: frozenset[str] = frozenset({"T", "TERRORIST", "TERRORISTS"})
_CT_ALIASES: frozenset[str] = frozenset(
    {"CT", "COUNTER-TERRORIST", "COUNTERTERRORIST", "COUNTER_TERRORIST"}
)


def parse_side(value: Any) -> Side | None:
    """Normalise any awpy/scoreboard side spelling to ``Side`` (or ``None``)."""
    if value is None:
        return None
    if isinstance(value, Side):
        return value
    s = str(value).upper()
    if s in _T_ALIASES:
        return Side.T
    if s in _CT_ALIASES:
        return Side.CT
    return None


HALFTIME_AFTER_ROUND = 12
OT_HALF_LENGTH = 3
OT_PERIOD_LENGTH = OT_HALF_LENGTH * 2  # one full overtime = two 3-round halves


def is_round_flipped(round_number: int) -> bool:
    """True if the round is played with sides flipped relative to ``side_start``.

    Regulation: R1-12 not flipped, R13-24 flipped.

    Overtime (R25+): teams never swap at the start of an OT period — they
    continue on the side they ended the previous period on (regulation ends
    flipped, so OT1 starts flipped). Within each 6-round period they swap
    once, at its halftime. So OT1 = [R25-27 flipped, R28-30 not], OT2 =
    [R31-33 not, R34-36 flipped], OT3 = [R37-39 flipped, R40-42 not], …:
    the per-period base side tracks the period's parity, NOT a uniform
    every-3-rounds toggle (which would wrongly swap at R30→R31).
    """
    if round_number <= HALFTIME_AFTER_ROUND:
        return False
    if round_number <= HALFTIME_AFTER_ROUND * 2:
        return True
    ot_round = round_number - HALFTIME_AFTER_ROUND * 2  # 1-based within OT
    period = (ot_round - 1) // OT_PERIOD_LENGTH  # 0-based OT period (OT1 == 0)
    second_half = (ot_round - 1) % OT_PERIOD_LENGTH >= OT_HALF_LENGTH
    # Even periods start flipped (regulation ended flipped); the period's
    # halftime swap inverts that for its second half.
    return (period % 2 == 0) != second_half


def player_side_in_round(side_start: Any, round_number: int) -> Side | None:
    """The side this player was actually on for ``round_number``.

    Returns ``None`` if ``side_start`` isn't a recognisable side.
    """
    start = parse_side(side_start)
    if start is None:
        return None
    return start.opposite if is_round_flipped(round_number) else start


def is_round_flipped_sql(round_number_col: _SQLExpr) -> ColumnElement[bool]:
    """SQL boolean: same semantics as ``is_round_flipped`` for an in-query column.

    OT branch mirrors the Python helper: an even-parity OT period starts
    flipped, and the period's halftime (``within >= OT_HALF_LENGTH``) inverts
    it. ``/`` and ``%`` are integer ops in Postgres, and the ELSE branch is
    only evaluated for rows where ``round_number > 24`` (so ``ot_round >= 1``).
    """
    ot_round = round_number_col - HALFTIME_AFTER_ROUND * 2  # 1-based within OT
    period_even = ((ot_round - 1) / OT_PERIOD_LENGTH) % 2 == 0
    second_half = (ot_round - 1) % OT_PERIOD_LENGTH >= OT_HALF_LENGTH
    return case(
        (round_number_col <= HALFTIME_AFTER_ROUND, False),
        (round_number_col <= HALFTIME_AFTER_ROUND * 2, True),
        # flipped == period_even XOR second_half
        else_=or_(
            and_(period_even, not_(second_half)),
            and_(not_(period_even), second_half),
        ),
    )


def player_side_in_round_sql(
    side_start_col: _SQLExpr,
    round_number_col: _SQLExpr,
) -> ColumnElement[str | None]:
    """SQL expression for the side the player was on in this round.

    Built from ``side_start`` and ``round_number`` columns. NULL passes
    through unchanged.
    """
    flipped_side = case(
        (side_start_col == Side.T.value, Side.CT.value),
        (side_start_col == Side.CT.value, Side.T.value),
        else_=None,
    )
    return case(
        (is_round_flipped_sql(round_number_col), flipped_side),
        else_=side_start_col,
    )


__all__ = [
    "HALFTIME_AFTER_ROUND",
    "OT_HALF_LENGTH",
    "Side",
    "is_round_flipped",
    "is_round_flipped_sql",
    "parse_side",
    "player_side_in_round",
    "player_side_in_round_sql",
]
