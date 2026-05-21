"""Side enum + MR12/OT side-swap helpers.

``Side`` is a ``StrEnum`` so its values compare equal to the raw ``"T"`` /
``"CT"`` strings already stored in the DB (``match_player.side_start``) and
floating around in detector / stats code. New code should prefer
``Side.T`` / ``Side.CT`` over the bare strings; legacy strings remain
interchangeable for free.

``parse_side`` is the one place that normalises every variant awpy emits
(``"TERRORIST"``, ``"COUNTER-TERRORIST"``, etc.) — call it instead of
re-implementing the ``in (...)`` check.

``is_round_flipped`` / ``player_side_in_round`` codify the CS2 Premier
side-swap rules:

  * Regulation halves are 12 rounds (MR12). Sides swap once at halftime
    (after round 12).
  * Overtime halves are 3 rounds each, starting at round 25. Sides swap
    every 3 rounds for the duration of OT.

Both the Python helpers and the matching SQL expression builders live
here so analysis, services, and persistence all share one source of
truth — this used to be duplicated in 2-3 places.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from sqlalchemy import case
from sqlalchemy.sql.elements import ColumnElement

# Loose alias — call sites pass either bare ``ColumnElement`` or the
# ``InstrumentedAttribute`` an ORM model column resolves to. Mypy's
# SQLAlchemy stubs don't reconcile the two, so we widen the parameter
# type instead of forcing every caller to ``.expression`` / cast.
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


# ----------------------------------------------------------------- swap math

HALFTIME_AFTER_ROUND = 12
OT_HALF_LENGTH = 3


def is_round_flipped(round_number: int) -> bool:
    """True if the round is played with sides flipped relative to ``side_start``.

    Regulation: R1-12 not flipped, R13-24 flipped.
    Overtime (R25+): swap every 3 rounds. OT half 1 (R25-27) NOT flipped;
    OT half 2 (R28-30) flipped; OT half 3 (R31-33) not flipped; etc.
    """
    if round_number <= HALFTIME_AFTER_ROUND:
        return False
    if round_number <= HALFTIME_AFTER_ROUND * 2:
        return True
    ot_round = round_number - HALFTIME_AFTER_ROUND * 2  # 1, 2, 3, …
    ot_half = (ot_round + OT_HALF_LENGTH - 1) // OT_HALF_LENGTH  # ceil-div
    return ot_half % 2 == 0


def player_side_in_round(side_start: Any, round_number: int) -> Side | None:
    """The side this player was actually on for ``round_number``.

    Returns ``None`` if ``side_start`` isn't a recognisable side.
    """
    start = parse_side(side_start)
    if start is None:
        return None
    return start.opposite if is_round_flipped(round_number) else start


# ----------------------------------------------------------------- SQL builders


def is_round_flipped_sql(round_number_col: _SQLExpr) -> ColumnElement[bool]:
    """SQL boolean: same semantics as ``is_round_flipped`` for an in-query column.

    The OT branch uses Postgres-friendly integer arithmetic: ceil-div of
    ``ot_round`` by ``OT_HALF_LENGTH`` gives the OT half, then even halves
    are flipped.
    """
    ot_round = round_number_col - HALFTIME_AFTER_ROUND * 2
    ot_half = (ot_round + OT_HALF_LENGTH - 1) / OT_HALF_LENGTH
    return case(
        (round_number_col <= HALFTIME_AFTER_ROUND, False),
        (round_number_col <= HALFTIME_AFTER_ROUND * 2, True),
        else_=(ot_half % 2 == 0),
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
