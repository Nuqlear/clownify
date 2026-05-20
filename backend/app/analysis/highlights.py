"""Highlight detection.

Each rule scans the parsed events and emits ``HighlightCandidateDetected``
records for any qualifying moment where the *primary actor* is a registered
friend (the ``friend_steam_ids`` set passed to ``detect_highlights``).

We don't deduplicate across rule types on purpose: a 5K round legitimately
fires `ace` AND `knife_kill` (if one of the five was a knife) AND
`awp_multi_frag` (if it was an AWP ace). The feed-card surface ranks by
``significance_score`` and shows top 2, so duplicate angles on one moment
are fine.

The actual `highlight_candidates` table row is built inside the persistence
layer from this dataclass.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from app.analysis.parser import ParsedDemo
from app.analysis.round_meta import RoundMeta

# Public table of significance scores. The feed ranks by score (desc) and
# shows top 2 per match as teasers (see web-ui spec).
SIGNIFICANCE_SCORES: dict[str, int] = {
    "ace": 100,
    "clutch_1v5_won": 95,
    "clutch_1v4_won": 90,
    "quadkill": 80,
    "clutch_1v3_won": 75,
    "ninja_defuse": 70,
    "triple": 50,
    "clutch_1v2_won": 45,
    "awp_multi_frag": 40,
    "wallbang_multi": 35,
    "util_heavy_round": 30,
    "pistol_round_mvp": 25,
    "multi_kill_5s": 25,
    "knife_kill": 20,
    "smoke_kill": 18,
    "grenade_kill": 18,
    "clutch_1v1_won": 15,
    "double": 10,
}

# 5-second multi-kill window in 64-tick units.
MULTI_KILL_WINDOW_TICKS = 5 * 64

# A player got this much util damage in one round → util-heavy.
UTIL_HEAVY_DAMAGE_THRESHOLD = 50

# Round numbers that are always pistol rounds (incl. OT pistols).
PISTOL_ROUND_NUMBERS: tuple[int, ...] = (1, 13, 25, 31)


@dataclass(frozen=True)
class HighlightCandidateDetected:
    """One detected highlight, ready for persistence."""

    type: str
    player_steam_id: int
    round_number: int
    tick_start: int
    tick_end: int
    description: str
    significance_score: int


def detect_highlights(
    parsed: ParsedDemo,
    *,
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    friend_steam_ids: set[int],
) -> list[HighlightCandidateDetected]:
    """Run every rule; return all candidates whose primary actor is a friend."""
    out: list[HighlightCandidateDetected] = []
    out += _detect_multi_kills(parsed, friend_steam_ids)
    out += _detect_multi_kill_within_5s(parsed, friend_steam_ids)
    out += _detect_clutches(parsed, rounds, rosters, friend_steam_ids)
    out += _detect_specialty_kills(parsed, friend_steam_ids)
    out += _detect_awp_multi_frag(parsed, friend_steam_ids)
    out += _detect_wallbang_multi(parsed, friend_steam_ids)
    out += _detect_util_heavy_round(parsed, friend_steam_ids)
    out += _detect_pistol_round_mvp(rounds, friend_steam_ids)
    out += _detect_ninja_defuse(rounds, rosters, parsed, friend_steam_ids)
    return out


# ---------------------------------------------------------------- detectors


def _detect_multi_kills(parsed: ParsedDemo, friends: set[int]) -> list[HighlightCandidateDetected]:
    if parsed.kills is None:
        return []
    by_round: dict[int, dict[int, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for row in parsed.kills.iter_rows(named=True):
        round_num = _int(row.get("round_num"))
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        tick = _int(row.get("tick"))
        if round_num is None or attacker is None or tick is None:
            continue
        if attacker not in friends or attacker == victim:
            continue
        by_round[round_num][attacker].append({"tick": tick, "weapon": row.get("weapon")})

    out: list[HighlightCandidateDetected] = []
    for round_num, attackers in by_round.items():
        for steam_id, kills in attackers.items():
            n = len(kills)
            if n < 2:
                continue
            kills.sort(key=lambda k: k["tick"])
            type_, score = _multi_kill_type_and_score(n)
            out.append(
                HighlightCandidateDetected(
                    type=type_,
                    player_steam_id=steam_id,
                    round_number=round_num,
                    tick_start=int(kills[0]["tick"]),
                    tick_end=int(kills[-1]["tick"]),
                    description=f"{n}K in round {round_num}",
                    significance_score=score,
                )
            )
    return out


def _multi_kill_type_and_score(n: int) -> tuple[str, int]:
    if n >= 5:
        return "ace", SIGNIFICANCE_SCORES["ace"]
    if n == 4:
        return "quadkill", SIGNIFICANCE_SCORES["quadkill"]
    if n == 3:
        return "triple", SIGNIFICANCE_SCORES["triple"]
    return "double", SIGNIFICANCE_SCORES["double"]


def _detect_multi_kill_within_5s(
    parsed: ParsedDemo, friends: set[int]
) -> list[HighlightCandidateDetected]:
    """3+ kills by one player inside a 5-second sliding window — separately
    from the per-round multi-kill (some 3Ks span 30s; this catches the
    explosive ones)."""
    if parsed.kills is None:
        return []
    by_player: dict[tuple[int, int], list[int]] = defaultdict(list)  # (round, steam) → tick list
    for row in parsed.kills.iter_rows(named=True):
        round_num = _int(row.get("round_num"))
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        tick = _int(row.get("tick"))
        if round_num is None or attacker is None or tick is None or attacker == victim:
            continue
        if attacker not in friends:
            continue
        by_player[(round_num, attacker)].append(tick)

    out: list[HighlightCandidateDetected] = []
    for (round_num, steam_id), ticks in by_player.items():
        ticks.sort()
        # Sliding-window: find the longest run inside a 5-second span.
        i = 0
        for j in range(len(ticks)):
            while ticks[j] - ticks[i] > MULTI_KILL_WINDOW_TICKS:
                i += 1
            if (j - i + 1) >= 3:
                out.append(
                    HighlightCandidateDetected(
                        type="multi_kill_5s",
                        player_steam_id=steam_id,
                        round_number=round_num,
                        tick_start=ticks[i],
                        tick_end=ticks[j],
                        description=f"{j - i + 1} kills in 5s, round {round_num}",
                        significance_score=SIGNIFICANCE_SCORES["multi_kill_5s"],
                    )
                )
                break  # one per player per round
    return out


def _detect_clutches(
    parsed: ParsedDemo,
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """1vN clutches won. Tick range = (entry tick, round end tick)."""
    if parsed.kills is None:
        return []

    rounds_by_num = {r.round_number: r for r in rounds}
    kills_by_round: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        round_num = _int(row.get("round_num"))
        if round_num is None:
            continue
        victim = _int(row.get("victim_steamid"))
        tick = _int(row.get("tick"))
        if victim is None or tick is None:
            continue
        kills_by_round[round_num].append(
            {"tick": tick, "victim": victim, "victim_side": _normalise_side(row.get("victim_side"))}
        )

    out: list[HighlightCandidateDetected] = []
    for round_num, kills in kills_by_round.items():
        round_meta = rounds_by_num.get(round_num)
        roster = rosters.get(round_num, {})
        if round_meta is None or not roster:
            continue

        t_alive: set[int] = {sid for sid, side in roster.items() if side == "T"}
        ct_alive: set[int] = {sid for sid, side in roster.items() if side == "CT"}

        kills.sort(key=lambda k: k["tick"])
        for k in kills:
            victim_id = int(k["victim"])
            side = k["victim_side"] or roster.get(victim_id)
            if side == "T":
                t_alive.discard(victim_id)
            elif side == "CT":
                ct_alive.discard(victim_id)

            clutcher: int | None = None
            opponents = 0
            clutcher_side: str | None = None
            if len(t_alive) == 1 and len(ct_alive) >= 1:
                clutcher = next(iter(t_alive))
                opponents = len(ct_alive)
                clutcher_side = "T"
            elif len(ct_alive) == 1 and len(t_alive) >= 1:
                clutcher = next(iter(ct_alive))
                opponents = len(t_alive)
                clutcher_side = "CT"

            if clutcher is None or clutcher not in friends:
                continue
            if not (1 <= opponents <= 5):
                continue
            if round_meta.winner_side != clutcher_side:
                # Only emit *won* clutches as highlights.
                break

            type_ = f"clutch_1v{opponents}_won"
            score = SIGNIFICANCE_SCORES.get(type_, 0)
            tick_end = int(k["tick"])  # we don't know exact round-end tick; use entry tick + last kill
            out.append(
                HighlightCandidateDetected(
                    type=type_,
                    player_steam_id=clutcher,
                    round_number=round_num,
                    tick_start=int(k["tick"]),
                    tick_end=tick_end,
                    description=f"1v{opponents} clutch won, round {round_num}",
                    significance_score=score,
                )
            )
            break  # one clutch per round
    return out


def _detect_specialty_kills(
    parsed: ParsedDemo, friends: set[int]
) -> list[HighlightCandidateDetected]:
    """Knife kills, grenade kills, smoke kills — each is one highlight per kill."""
    if parsed.kills is None:
        return []
    out: list[HighlightCandidateDetected] = []
    for row in parsed.kills.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if attacker is None or attacker == victim or attacker not in friends:
            continue
        if round_num is None or tick is None:
            continue
        weapon = (row.get("weapon") or "").lower()

        type_: str | None = None
        if "knife" in weapon or weapon == "bayonet":
            type_ = "knife_kill"
        elif weapon in ("hegrenade", "he") or "molotov" in weapon or "incendiary" in weapon or "inferno" in weapon:
            type_ = "grenade_kill"
        elif row.get("thrusmoke") or row.get("through_smoke"):
            type_ = "smoke_kill"

        if type_ is None:
            continue
        out.append(
            HighlightCandidateDetected(
                type=type_,
                player_steam_id=attacker,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"{type_.replace('_', ' ').title()}, round {round_num}",
                significance_score=SIGNIFICANCE_SCORES[type_],
            )
        )
    return out


def _detect_awp_multi_frag(
    parsed: ParsedDemo, friends: set[int]
) -> list[HighlightCandidateDetected]:
    """Rounds where a friend got 3+ AWP kills."""
    if parsed.kills is None:
        return []
    counts: dict[tuple[int, int], list[int]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        weapon = (row.get("weapon") or "").lower()
        if attacker is None or attacker == victim or attacker not in friends:
            continue
        if round_num is None or tick is None or weapon != "awp":
            continue
        counts[(round_num, attacker)].append(tick)

    out: list[HighlightCandidateDetected] = []
    for (round_num, steam_id), ticks in counts.items():
        if len(ticks) < 3:
            continue
        ticks.sort()
        out.append(
            HighlightCandidateDetected(
                type="awp_multi_frag",
                player_steam_id=steam_id,
                round_number=round_num,
                tick_start=ticks[0],
                tick_end=ticks[-1],
                description=f"{len(ticks)} AWP kills, round {round_num}",
                significance_score=SIGNIFICANCE_SCORES["awp_multi_frag"],
            )
        )
    return out


def _detect_wallbang_multi(
    parsed: ParsedDemo, friends: set[int]
) -> list[HighlightCandidateDetected]:
    """Rounds where a friend got 2+ wallbang kills."""
    if parsed.kills is None:
        return []
    counts: dict[tuple[int, int], list[int]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if attacker is None or attacker == victim or attacker not in friends:
            continue
        if round_num is None or tick is None:
            continue
        if not (row.get("penetrated") or row.get("is_wallbang")):
            continue
        counts[(round_num, attacker)].append(tick)

    out: list[HighlightCandidateDetected] = []
    for (round_num, steam_id), ticks in counts.items():
        if len(ticks) < 2:
            continue
        ticks.sort()
        out.append(
            HighlightCandidateDetected(
                type="wallbang_multi",
                player_steam_id=steam_id,
                round_number=round_num,
                tick_start=ticks[0],
                tick_end=ticks[-1],
                description=f"{len(ticks)} wallbang kills, round {round_num}",
                significance_score=SIGNIFICANCE_SCORES["wallbang_multi"],
            )
        )
    return out


def _detect_util_heavy_round(
    parsed: ParsedDemo, friends: set[int]
) -> list[HighlightCandidateDetected]:
    """Rounds where a friend dealt 50+ damage from grenades (HE+molotov)."""
    if parsed.damages is None:
        return []
    # Prefer HP-clamped damage (dmg_health_real); see persistence._insert_damages.
    dmg_col = _pick(parsed.damages, "dmg_health_real", "dmg_health", "damage", "hp_damage")
    if dmg_col is None:
        return []

    totals: dict[tuple[int, int], int] = defaultdict(int)
    ranges: dict[tuple[int, int], tuple[int, int]] = {}
    for row in parsed.damages.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if attacker is None or attacker == victim or attacker not in friends:
            continue
        if round_num is None or tick is None:
            continue
        weapon = (row.get("weapon") or "").lower()
        if "hegrenade" not in weapon and "molotov" not in weapon and "incendiary" not in weapon and "inferno" not in weapon:
            continue
        amount = int(row.get(dmg_col) or 0)
        if amount <= 0:
            continue
        key = (round_num, attacker)
        totals[key] += amount
        if key not in ranges:
            ranges[key] = (tick, tick)
        else:
            start, end = ranges[key]
            ranges[key] = (min(start, tick), max(end, tick))

    out: list[HighlightCandidateDetected] = []
    for key, total in totals.items():
        if total < UTIL_HEAVY_DAMAGE_THRESHOLD:
            continue
        round_num, steam_id = key
        start, end = ranges[key]
        out.append(
            HighlightCandidateDetected(
                type="util_heavy_round",
                player_steam_id=steam_id,
                round_number=round_num,
                tick_start=start,
                tick_end=end,
                description=f"{total} util damage, round {round_num}",
                significance_score=SIGNIFICANCE_SCORES["util_heavy_round"],
            )
        )
    return out


def _detect_pistol_round_mvp(
    rounds: list[RoundMeta], friends: set[int]
) -> list[HighlightCandidateDetected]:
    """Pistol round MVPs (round 1, 13, OT pistols) by a registered friend."""
    out: list[HighlightCandidateDetected] = []
    for r in rounds:
        if r.round_number not in PISTOL_ROUND_NUMBERS:
            continue
        if r.mvp_steam_id is None or r.mvp_steam_id not in friends:
            continue
        out.append(
            HighlightCandidateDetected(
                type="pistol_round_mvp",
                player_steam_id=r.mvp_steam_id,
                round_number=r.round_number,
                tick_start=0,
                tick_end=int(r.duration_seconds or 0) * 64,
                description=f"Pistol round MVP, round {r.round_number}",
                significance_score=SIGNIFICANCE_SCORES["pistol_round_mvp"],
            )
        )
    return out


def _detect_ninja_defuse(
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    parsed: ParsedDemo,
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Defuses won where the defuser was the lone CT alive (1vN-style)."""
    if parsed.kills is None:
        return []

    rounds_by_num = {r.round_number: r for r in rounds}
    kills_by_round: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        round_num = _int(row.get("round_num"))
        victim = _int(row.get("victim_steamid"))
        if round_num is None or victim is None:
            continue
        kills_by_round[round_num].append(
            {"victim": victim, "victim_side": _normalise_side(row.get("victim_side"))}
        )

    out: list[HighlightCandidateDetected] = []
    for round_num, kills in kills_by_round.items():
        r = rounds_by_num.get(round_num)
        if r is None or r.win_type != "defuse" or r.winner_side != "CT":
            continue
        roster = rosters.get(round_num, {})
        ct_roster = {sid for sid, side in roster.items() if side == "CT"}
        deaths = Counter(k["victim_side"] for k in kills)
        # Heuristic: if 4 of 5 CTs were dead by round end and round won by defuse,
        # the surviving CT (if a friend) gets a ninja-defuse highlight.
        if deaths.get("CT", 0) < 4:
            continue
        # Identify the surviving CT.
        dead_cts = {int(k["victim"]) for k in kills if k["victim_side"] == "CT"}
        survivors = ct_roster - dead_cts
        if len(survivors) != 1:
            continue
        ninja = next(iter(survivors))
        if ninja not in friends:
            continue
        out.append(
            HighlightCandidateDetected(
                type="ninja_defuse",
                player_steam_id=ninja,
                round_number=round_num,
                tick_start=int(r.bomb_plant_tick or 0),
                tick_end=int(r.defuse_tick or r.bomb_plant_tick or 0),
                description=f"Ninja defuse, round {round_num}",
                significance_score=SIGNIFICANCE_SCORES["ninja_defuse"],
            )
        )
    return out


# ------------------------------------------------------------------ helpers


def _normalise_side(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).upper()
    if s in ("T", "TERRORIST", "TERRORISTS"):
        return "T"
    if s in ("CT", "COUNTER-TERRORIST", "COUNTERTERRORIST", "COUNTER_TERRORIST"):
        return "CT"
    return None


def _pick(df: Any, *names: str) -> str | None:
    for n in names:
        if n in df.columns:
            return n
    return None


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


__all__ = [
    "HighlightCandidateDetected",
    "SIGNIFICANCE_SCORES",
    "detect_highlights",
]
