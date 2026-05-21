"""Detector base class + DetectionContext.

The detector framework's contract:

  * Each rule is a ``Detector`` subclass that implements ``detect(ctx)``
    and returns a list of ``HighlightCandidateDetected``.
  * ``DetectionContext`` precomputes everything multiple detectors share
    (round-start equip values, the damage column name, a round-number
    lookup) and exposes typed iterators that hide the polars row dict.
  * ``ctx.make_candidate(...)`` is the single place that fills in
    ``polarity`` / ``base_score`` / ``actor_side`` from the META registry
    + roster — detectors no longer set those by hand.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Iterator

from app.analysis.core.pick import pick_col as _pick_col
from app.analysis.core.coerce import to_int as _int
from app.analysis.highlights.types import META, HighlightType, Polarity
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.rounds.round_meta import RoundMeta
from app.analysis.core.side import Side, parse_side


@dataclass(frozen=True)
class HighlightCandidateDetected:
    """One detected highlight, ready for persistence.

    ``context_multiplier`` is filled in by ``parser_worker.parse_match``
    *after* detection — detectors don't need to know about weights at all.
    """

    type: str
    polarity: Polarity
    player_steam_id: int
    round_number: int
    tick_start: int
    tick_end: int
    description: str
    base_score: int
    context_multiplier: float = 1.0
    is_round_ender: bool = False
    actor_side: str | None = None


# ----------------------------------------------------------------- row tuples


@dataclass(frozen=True)
class KillRow:
    round_num: int
    tick: int
    attacker: int | None
    victim: int | None
    weapon: str
    raw: dict[str, Any]  # for niche columns (penetrated, noscope, assistedflash, ...)

    @property
    def victim_side(self) -> Side | None:
        return parse_side(self.raw.get("victim_side"))


@dataclass(frozen=True)
class DamageRow:
    round_num: int
    tick: int
    attacker: int | None
    victim: int | None
    weapon: str
    amount: int


@dataclass(frozen=True)
class FlashRow:
    round_num: int
    tick: int
    attacker: int | None
    victim: int | None  # awpy's ``flashed_steamid``
    duration: float | None


@dataclass(frozen=True)
class ShotRow:
    round_num: int
    tick: int
    player: int | None
    weapon: str


# ----------------------------------------------------------------- context


class DetectionContext:
    """Shared state + iterators handed to every detector.

    Precomputes a few things that multiple detectors need:
      * ``round_start_equip`` — ``(round, steam_id) -> equip_value`` lookup,
        used by clutch-meaningful + eco-victim gates.
      * ``damage_col`` — the first existing of awpy's HP-damage columns,
        resolved once instead of by every damage-reading detector.
      * ``rounds_by_num`` — ``RoundMeta`` keyed by round number.
    """

    def __init__(
        self,
        *,
        parsed: ParsedDemo,
        rounds: list[RoundMeta],
        rosters: dict[int, dict[int, Side]],
        friend_steam_ids: set[int],
    ) -> None:
        self.parsed = parsed
        self.rounds = rounds
        self.rosters = rosters
        self.friends = friend_steam_ids
        self.rounds_by_num: dict[int, RoundMeta] = {r.round_number: r for r in rounds}
        self.damage_col: str | None = self._pick_dmg_col()
        self.round_start_equip: dict[tuple[int, int], int] = self._compute_round_start_equip()

    # ------------------------------------------------------------ row iters

    def iter_kills(self) -> Iterator[KillRow]:
        df = self.parsed.kills
        if df is None:
            return
        for row in df.iter_rows(named=True):
            round_num = _int(row.get("round_num"))
            tick = _int(row.get("tick"))
            if round_num is None or tick is None:
                continue
            yield KillRow(
                round_num=round_num,
                tick=tick,
                attacker=_int(row.get("attacker_steamid")),
                victim=_int(row.get("victim_steamid")),
                weapon=str(row.get("weapon") or "").lower(),
                raw=row,
            )

    def iter_damages(self) -> Iterator[DamageRow]:
        df = self.parsed.damages
        if df is None or self.damage_col is None:
            return
        col = self.damage_col
        for row in df.iter_rows(named=True):
            round_num = _int(row.get("round_num"))
            tick = _int(row.get("tick"))
            if round_num is None or tick is None:
                continue
            amount = _int(row.get(col)) or 0
            yield DamageRow(
                round_num=round_num,
                tick=tick,
                attacker=_int(row.get("attacker_steamid")),
                victim=_int(row.get("victim_steamid")),
                weapon=str(row.get("weapon") or "").lower(),
                amount=amount,
            )

    def iter_flashes(self) -> Iterator[FlashRow]:
        df = self.parsed.flashes
        if df is None or "blind_duration" not in df.columns:
            return
        for row in df.iter_rows(named=True):
            round_num = _int(row.get("round_num"))
            tick = _int(row.get("tick"))
            if round_num is None or tick is None:
                continue
            duration_raw = row.get("blind_duration")
            duration = float(duration_raw) if duration_raw is not None else None
            yield FlashRow(
                round_num=round_num,
                tick=tick,
                attacker=_int(row.get("attacker_steamid")),
                victim=_int(row.get("flashed_steamid")),
                duration=duration,
            )

    def iter_shots(self) -> Iterator[ShotRow]:
        df = self.parsed.shots
        if df is None:
            return
        weapon_col = _pick_col(df, "weapon", "weapon_name")
        if weapon_col is None:
            return
        for row in df.iter_rows(named=True):
            round_num = _int(row.get("round_num"))
            tick = _int(row.get("tick"))
            if round_num is None or tick is None:
                continue
            yield ShotRow(
                round_num=round_num,
                tick=tick,
                player=_int(row.get("player_steamid") or row.get("attacker_steamid")),
                weapon=str(row.get(weapon_col) or "").lower(),
            )

    # ------------------------------------------------------------ roster

    def roster_side(self, round_num: int, steam_id: int | None) -> Side | None:
        if steam_id is None:
            return None
        side_str = self.rosters.get(round_num, {}).get(steam_id)
        return parse_side(side_str)

    def are_teammates(self, round_num: int, a: int | None, b: int | None) -> bool:
        sa = self.roster_side(round_num, a)
        sb = self.roster_side(round_num, b)
        return sa is not None and sa is sb

    def are_opponents(self, round_num: int, a: int | None, b: int | None) -> bool:
        sa = self.roster_side(round_num, a)
        sb = self.roster_side(round_num, b)
        return sa is not None and sb is not None and sa is not sb

    def is_friend(self, steam_id: int | None) -> bool:
        return steam_id is not None and steam_id in self.friends

    # ------------------------------------------------------------ candidate

    def make_candidate(
        self,
        *,
        type: HighlightType | str,
        player_steam_id: int,
        round_number: int,
        tick_start: int,
        tick_end: int,
        description: str,
        is_round_ender: bool = False,
        actor_side: Side | str | None = None,
    ) -> HighlightCandidateDetected:
        """Build a ``HighlightCandidateDetected`` with META-derived defaults.

        ``polarity`` and ``base_score`` always come from the META registry —
        callers don't pass them. ``actor_side`` defaults to the player's
        roster side for the given round if not provided.
        """
        key = HighlightType(type) if not isinstance(type, HighlightType) else type
        meta = META[key]
        side: Side | None
        if actor_side is None:
            side = self.roster_side(round_number, player_steam_id)
        elif isinstance(actor_side, Side):
            side = actor_side
        else:
            side = parse_side(actor_side)
        return HighlightCandidateDetected(
            type=key.value,
            polarity=meta.polarity,
            player_steam_id=player_steam_id,
            round_number=round_number,
            tick_start=int(tick_start),
            tick_end=int(tick_end),
            description=description,
            base_score=meta.base_score,
            is_round_ender=is_round_ender,
            actor_side=side.value if side is not None else None,
        )

    # ------------------------------------------------------------ internals

    def _pick_dmg_col(self) -> str | None:
        df = self.parsed.damages
        if df is None:
            return None
        return _pick_col(df, "dmg_health_real", "dmg_health", "damage", "hp_damage")

    def _compute_round_start_equip(self) -> dict[tuple[int, int], int]:
        """``(round, steam_id) -> round_start_equip_value`` lookup.

        Used by clutch-meaningful + eco-victim gates. Returns ``{}`` when
        the ticks DataFrame is missing or doesn't carry an equip column.
        """
        ticks = self.parsed.ticks
        if ticks is None:
            return {}
        state_col = _pick_col(
            ticks,
            "round_start_equip_value",
            "current_equip_value",
            "equip_value",
            "equipment_value",
        )
        round_col = _pick_col(ticks, "round_num", "round")
        tick_col = _pick_col(ticks, "tick")
        steam_col = _pick_col(ticks, "steamid", "player_steamid")
        if state_col is None or round_col is None or tick_col is None or steam_col is None:
            return {}

        out: dict[tuple[int, int], int] = {}
        best_tick: dict[tuple[int, int], int] = {}
        for row in ticks.iter_rows(named=True):
            rnum = _int(row.get(round_col))
            sid = _int(row.get(steam_col))
            tick = _int(row.get(tick_col))
            eq = _int(row.get(state_col))
            if rnum is None or sid is None or tick is None or eq is None:
                continue
            key = (rnum, sid)
            if key not in best_tick or tick < best_tick[key]:
                best_tick[key] = tick
                out[key] = eq
        return out


# ----------------------------------------------------------------- detector


class Detector(ABC):
    """Abstract base for highlight detectors.

    Subclasses set ``key`` to their primary ``HighlightType`` (used only
    for debug logging / discoverability — multi-type detectors like
    ``SpecialtyKillsDetector`` set it to the most representative type).
    """

    key: HighlightType

    @abstractmethod
    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        """Scan the context, return all candidates for this rule."""
        ...


__all__ = [
    "DamageRow",
    "Detector",
    "DetectionContext",
    "FlashRow",
    "HighlightCandidateDetected",
    "KillRow",
    "ShotRow",
]
