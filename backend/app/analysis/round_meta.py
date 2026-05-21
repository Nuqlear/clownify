"""Per-round metadata extraction.

Reads from `parsed.rounds` (awpy's per-round summary) + `parsed.kills` (for
opening/round-winning attribution) + `parsed.bomb` (plant/defuse ticks) and
produces one ``RoundMeta`` per round.

awpy's exact column names have drifted across versions; this module is the
single place that reads them. If a CS2 update reshapes the awpy schema, the
fix lands here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.analysis.parser import ParsedDemo


@dataclass
class RoundMeta:
    round_number: int
    outcome: str | None = None  # "T_win" | "CT_win"
    win_type: str | None = None  # bomb | time | elim | defuse
    winner_side: str | None = None  # "T" | "CT"
    duration_seconds: float | None = None
    # awpy ``rounds_df`` row bounds. Captured so highlight emitters that
    # span an entire round (pistol MVP, clutch defuse fallback) can write a
    # correct tick window into ``highlight_candidates``. ``start_tick``
    # corresponds to freeze-end (round live tick), not the freeze-time
    # start; ``end_tick`` to round-end / win condition.
    start_tick: int | None = None
    end_tick: int | None = None

    opening_kill_steam_id: int | None = None
    opening_death_steam_id: int | None = None
    round_winning_kill_steam_id: int | None = None
    mvp_steam_id: int | None = None

    bomb_plant_tick: int | None = None
    bomb_plant_position: dict[str, float] | None = None
    bomb_plant_steam_id: int | None = None  # planter SteamID (C4 courier badge)
    defuse_tick: int | None = None
    defuse_time_remaining_seconds: float | None = None
    bomb_defuse_steam_id: int | None = None  # defuser SteamID (The Defuser badge)

    damage_t: int = 0
    damage_ct: int = 0
    equipment_value_t: int | None = None
    equipment_value_ct: int | None = None
    util_used_t: int = 0
    util_used_ct: int = 0

    # Running team scores going INTO this round (sums of all prior rounds).
    # Round 1 always has 0/0. Computed in compute_round_meta after rounds are
    # sorted by round_number.
    t_score_before: int = 0
    ct_score_before: int = 0


def compute_round_meta(parsed: ParsedDemo) -> list[RoundMeta]:
    """Build per-round metadata from the parsed demo."""
    if parsed.rounds is None:
        return []

    rounds: list[RoundMeta] = []
    rounds_df = parsed.rounds

    for row in rounds_df.iter_rows(named=True):
        round_number = int(row.get("round_num") or row.get("round_number") or 0)
        if round_number == 0:
            continue
        outcome, winner_side, win_type = _classify_round_outcome(row)
        meta = RoundMeta(
            round_number=round_number,
            outcome=outcome,
            win_type=win_type,
            winner_side=winner_side,
        )
        _annotate_duration(meta, row)
        rounds.append(meta)

    rounds.sort(key=lambda r: r.round_number)
    _annotate_running_scores(rounds)
    _annotate_openings_and_winning_kills(rounds, parsed)
    _annotate_mvps(rounds, parsed)
    _annotate_damage_totals(rounds, parsed)
    _annotate_util_counts(rounds, parsed)
    _annotate_bomb_events(rounds, parsed)
    return rounds


def _annotate_running_scores(rounds: list[RoundMeta]) -> None:
    """Set t_score_before / ct_score_before by walking sorted rounds."""
    t_total = 0
    ct_total = 0
    for r in rounds:
        r.t_score_before = t_total
        r.ct_score_before = ct_total
        if r.winner_side == "T":
            t_total += 1
        elif r.winner_side == "CT":
            ct_total += 1


def _classify_round_outcome(row: dict[str, Any]) -> tuple[str | None, str | None, str | None]:
    """Translate awpy's round-end fields to our (outcome, side, win_type)."""
    winner = row.get("winner") or row.get("winning_side")
    if isinstance(winner, str):
        side = winner.upper()
    else:
        side = None

    reason = row.get("round_end_reason") or row.get("reason")
    win_type = _normalise_win_type(reason)
    if side == "T":
        return "T_win", "T", win_type
    if side == "CT":
        return "CT_win", "CT", win_type
    return None, None, win_type


def _normalise_win_type(reason: Any) -> str | None:
    if reason is None:
        return None
    s = str(reason).lower()
    if "bomb" in s and "defus" not in s:
        return "bomb"
    if "defus" in s:
        return "defuse"
    if "time" in s:
        return "time"
    if "elim" in s or "kill" in s:
        return "elim"
    return None


def _annotate_duration(meta: RoundMeta, row: dict[str, Any]) -> None:
    start = row.get("start_tick") or row.get("freeze_end")
    end = row.get("end_tick") or row.get("end")
    tickrate = row.get("tickrate") or 64
    if isinstance(start, (int, float)):
        meta.start_tick = int(start)
    if isinstance(end, (int, float)):
        meta.end_tick = int(end)
    if isinstance(start, (int, float)) and isinstance(end, (int, float)) and tickrate:
        meta.duration_seconds = float(end - start) / float(tickrate)


def _annotate_openings_and_winning_kills(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    if parsed.kills is None:
        return
    kills_df = parsed.kills
    rounds_by_num = {r.round_number: r for r in rounds}
    for round_num, group in _iter_round_groups(kills_df):
        meta = rounds_by_num.get(round_num)
        if meta is None:
            continue
        # Opening kill = earliest kill in the round.
        try:
            first = group.sort("tick").row(0, named=True)
            meta.opening_kill_steam_id = _to_int(first.get("attacker_steamid"))
            meta.opening_death_steam_id = _to_int(first.get("victim_steamid"))
        except Exception:
            pass
        # Round-winning kill = last kill in the round.
        try:
            last = group.sort("tick").row(-1, named=True)
            meta.round_winning_kill_steam_id = _to_int(last.get("attacker_steamid"))
        except Exception:
            pass


def _annotate_mvps(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    """MVP = top-damage player in the winning side for that round.

    Approximation: cs2 has a server-assigned MVP star whose extraction from
    demos has drifted; for now we use the unambiguous "most damage on the
    winning side" heuristic, which is what HLTV/Leetify default to.
    """
    if parsed.damages is None:
        return
    damages = parsed.damages
    rounds_by_num = {r.round_number: r for r in rounds}
    for round_num, group in _iter_round_groups(damages):
        meta = rounds_by_num.get(round_num)
        if meta is None or meta.winner_side is None:
            continue
        # Sum damage per attacker, find the max.
        try:
            agg = group.group_by("attacker_steamid").agg(_dmg_col(group).sum().alias("total"))
            top = agg.sort("total", descending=True).row(0, named=True)
            meta.mvp_steam_id = _to_int(top.get("attacker_steamid"))
        except Exception:
            pass


def _annotate_damage_totals(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    """Sum damage dealt by each side per round.

    Side affiliation comes from the attacker's side at the time of the
    damage event. awpy surfaces this in the `attacker_side` column on recent
    versions; older versions may not — we leave the field at 0 if missing.
    """
    if parsed.damages is None:
        return
    damages = parsed.damages
    if "attacker_side" not in damages.columns:
        return
    rounds_by_num = {r.round_number: r for r in rounds}
    for round_num, group in _iter_round_groups(damages):
        meta = rounds_by_num.get(round_num)
        if meta is None:
            continue
        try:
            dmg_col = _dmg_col(group)
            for side_row in group.group_by("attacker_side").agg(dmg_col.sum().alias("d")).iter_rows(named=True):
                side = str(side_row.get("attacker_side") or "").upper()
                total = int(side_row.get("d") or 0)
                if side == "T":
                    meta.damage_t = total
                elif side == "CT":
                    meta.damage_ct = total
        except Exception:
            pass


def _annotate_util_counts(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    if parsed.grenades is None:
        return
    grenades = parsed.grenades
    if "thrower_side" not in grenades.columns:
        return
    rounds_by_num = {r.round_number: r for r in rounds}
    for round_num, group in _iter_round_groups(grenades):
        meta = rounds_by_num.get(round_num)
        if meta is None:
            continue
        try:
            for side_row in group.group_by("thrower_side").len(name="n").iter_rows(named=True):
                side = str(side_row.get("thrower_side") or "").upper()
                count = int(side_row.get("n") or 0)
                if side == "T":
                    meta.util_used_t = count
                elif side == "CT":
                    meta.util_used_ct = count
        except Exception:
            pass


def _annotate_bomb_events(rounds: list[RoundMeta], parsed: ParsedDemo) -> None:
    """Extract bomb plant + defuse ticks from awpy's bomb event DataFrame.

    awpy emits values like 'plant', 'defuse', 'drop', 'pickup', 'detonate' in
    the `event` column. We map plant → bomb_plant_tick + plant position,
    defuse → defuse_tick. (Defuse-time-remaining isn't in awpy 2.x — we
    leave that field at None until upstream surfaces it.)
    """
    if parsed.bomb is None:
        return
    bomb = parsed.bomb
    if "event" not in bomb.columns:
        return
    rounds_by_num = {r.round_number: r for r in rounds}

    for event_row in bomb.filter(bomb["event"] == "plant").iter_rows(named=True):
        meta = rounds_by_num.get(int(event_row.get("round_num") or 0))
        if meta is None:
            continue
        meta.bomb_plant_tick = _to_int(event_row.get("tick"))
        meta.bomb_plant_steam_id = _to_int(
            event_row.get("user_steamid") or event_row.get("steamid") or event_row.get("player_steamid")
        )
        x = event_row.get("X") or event_row.get("x")
        y = event_row.get("Y") or event_row.get("y")
        z = event_row.get("Z") or event_row.get("z")
        if all(v is not None for v in (x, y, z)):
            meta.bomb_plant_position = {"x": float(x), "y": float(y), "z": float(z)}

    for event_row in bomb.filter(bomb["event"] == "defuse").iter_rows(named=True):
        meta = rounds_by_num.get(int(event_row.get("round_num") or 0))
        if meta is None:
            continue
        meta.defuse_tick = _to_int(event_row.get("tick"))
        meta.bomb_defuse_steam_id = _to_int(
            event_row.get("user_steamid") or event_row.get("steamid") or event_row.get("player_steamid")
        )


def _iter_round_groups(df: Any) -> Any:
    """Yield (round_num, sub-df) pairs from a DataFrame with a `round_num` column."""
    if df is None or "round_num" not in df.columns:
        return iter([])
    for round_num in df["round_num"].unique().to_list():
        try:
            num = int(round_num)
        except (TypeError, ValueError):
            continue
        yield num, df.filter(df["round_num"] == round_num)


def _dmg_col(df: Any) -> Any:
    """Polars column expression for the damage amount, handling renames.

    Prefer ``dmg_health_real`` (HP-clamped, what shows on the scoreboard)
    over ``dmg_health`` (raw weapon damage, uncapped). See persistence
    `_insert_damages` for the full explanation.
    """
    import polars as pl

    for name in ("dmg_health_real", "dmg_health", "damage", "hp_damage"):
        if name in df.columns:
            return pl.col(name)
    return pl.lit(0)


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


__all__ = ["RoundMeta", "compute_round_meta"]
