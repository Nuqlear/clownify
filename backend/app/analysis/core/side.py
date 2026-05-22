"""Side enum + MR12/OT side-swap helpers.

``Side`` is a ``StrEnum`` so its values compare equal to the raw ``"T"`` /
``"CT"`` strings stored in ``match_player.side_start`` — DB writes via
``.value`` and string comparisons in raw Polars filter expressions both
work without conversion.

``is_round_flipped`` / ``player_side_in_round`` codify the CS2 Premier
side-swap rules:

  * Regulation halves are 12 rounds (MR12). Sides swap once at halftime
    (after round 12).
  * Overtime halves are 3 rounds each, starting at round 25. Teams DO
    NOT swap at the start of OT — they continue on the side they ended
    regulation on. Sides swap after every 3 OT rounds (R27→R28,
    R30→R31, …).

Both Python helpers and matching SQL expression builders live here so
analysis, services, and persistence all share one source of truth.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from sqlalchemy import case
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


def is_round_flipped(round_number: int) -> bool:
    """True if the round is played with sides flipped relative to ``side_start``.

    Regulation: R1-12 not flipped, R13-24 flipped.
    Overtime (R25+): no swap at OT start — teams continue on the side they
    ended regulation on. Swap every 3 OT rounds. So OT half 1 (R25-27) is
    flipped (same as R24); OT half 2 (R28-30) is NOT flipped; OT half 3
    (R31-33) flipped; etc.
    """
    if round_number <= HALFTIME_AFTER_ROUND:
        return False
    if round_number <= HALFTIME_AFTER_ROUND * 2:
        return True
    ot_round = round_number - HALFTIME_AFTER_ROUND * 2
    ot_half = (ot_round + OT_HALF_LENGTH - 1) // OT_HALF_LENGTH
    return ot_half % 2 == 1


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

    OT branch uses ceil-div of ``ot_round`` by ``OT_HALF_LENGTH``; odd OT
    halves are flipped (no swap at OT start, swap after every 3 OT rounds).
    """
    ot_round = round_number_col - HALFTIME_AFTER_ROUND * 2
    ot_half = (ot_round + OT_HALF_LENGTH - 1) / OT_HALF_LENGTH
    return case(
        (round_number_col <= HALFTIME_AFTER_ROUND, False),
        (round_number_col <= HALFTIME_AFTER_ROUND * 2, True),
        else_=(ot_half % 2 == 1),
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
