"""Highlight detection.

Each rule scans the parsed events and emits ``HighlightCandidateDetected``
records for any qualifying moment where the *primary actor* is a registered
friend (or, for inverse lowlights like ``got_knifed``, the *victim* is).

We don't deduplicate across rule types on purpose: an ``ace`` and a
``multi_kill_5_in_5s`` for the same round both fire. The feed-card surface
ranks by ``significance_score`` and shows top 2, so duplicate angles on one
moment are fine.

Significance is layered (see ``app.analysis.weights``)::

    significance_score = round(base_score * match_weight * play_weight)

Detectors here emit ``base_score`` and ``polarity``; the context multiplier
is layered on in ``parser_worker.parse_match`` after detection so the
weights module stays pure and detectors stay testable.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from app.analysis.highlight_types import (
    BASE_SCORES,
    LOWLIGHT_TYPES,
    NEUTRAL_TYPES,
    POLARITY,
    HighlightType,
    Polarity,
)
from app.analysis.parser import ParsedDemo
from app.analysis.round_meta import RoundMeta

# Per-type base score / polarity / lowlight + neutral sets are now defined
# in app.analysis.highlight_types as the single source of truth. The
# imports above re-export them for backwards-compatible string-key access
# from existing call sites; detectors below use HighlightType enum members
# directly for the `type` field of emitted candidates.
_ = (BASE_SCORES, LOWLIGHT_TYPES, NEUTRAL_TYPES, POLARITY, Polarity)  # noqa: F841


# 5-second multi-kill window in 64-tick units.
MULTI_KILL_WINDOW_TICKS = 5 * 64

# A player got this much util damage in one round → util-heavy.
UTIL_HEAVY_DAMAGE_THRESHOLD = 50

# Round numbers that are always pistol rounds (incl. OT pistols).
PISTOL_ROUND_NUMBERS: tuple[int, ...] = (1, 13, 25, 31)

# Thresholds for `clutch_is_meaningful` gate.
ECO_EQUIP_CEILING = 2000
FULL_BUY_EQUIP_FLOOR = 3500
LATE_ROUND_THRESHOLD = 12
CLOSE_SCORE_GAP = 2
OVERTIME_ROUND_THRESHOLD = 24

# Lowlight thresholds.
SELF_FLASH_MIN_DURATION_S = 2.0
SELF_FLASH_DEATH_WINDOW_TICKS = 192  # 3s @ 64 tickrate
TEAM_FLASH_LONG_MIN_DURATION_S = 3.0
TEAM_DAMAGE_HIGH_THRESHOLD = 80
ZERO_DAMAGE_MIN_ALIVE_TICKS = 45 * 64  # 45 seconds alive in the round
WHIFFED_AWP_MIN_SHOTS = 3
ECO_VICTIM_ATTACKER_EQUIP_CEILING = 1500
ECO_VICTIM_VICTIM_EQUIP_FLOOR = 3500

# Pistol weapon names (CS2 internal). Used by eco_victim.
PISTOL_WEAPONS: frozenset[str] = frozenset(
    {
        "usp_silencer",
        "hkp2000",
        "glock",
        "p250",
        "fiveseven",
        "tec9",
        "cz75a",
        "deagle",
        "revolver",
        "elite",
    }
)

# Grenade weapon names — used by self_kill_grenade and nade_in_hand_at_death.
GRENADE_WEAPONS: frozenset[str] = frozenset(
    {
        "hegrenade",
        "molotov",
        "incgrenade",
        "incendiary",
        "inferno",
        "flashbang",
        "smokegrenade",
        "smoke",
        "decoy",
    }
)

# Weapons indicating a fall / world-suicide. ``""`` and ``"world"`` both appear
# in awpy depending on demoparser2 version.
WORLD_WEAPONS: frozenset[str] = frozenset({"world", "worldspawn", "", "trigger_hurt"})

# AWP collateral: two kills by the same attacker within this many ticks count
# as a single-bullet penetration double. 4 ticks ≈ 62 ms — covers same-tick
# and adjacent-tick artefacts in awpy's event ordering.
AWP_COLLAT_TICK_WINDOW = 4

# Knife fight: two players each landed a knife hit within this window.
KNIFE_FIGHT_TICK_WINDOW = 4 * 64  # 4 seconds

# Last-second defuse: bomb defused with under this many ticks of fuse left.
LAST_SECOND_DEFUSE_MAX_REMAINING_TICKS = 2 * 64  # 2 seconds

# Multi-blind: each enemy must be blinded for ≥ this duration to count.
# Under 1s is barely useful — a flash from a bad angle blinks past, the enemy
# turns around faster than they can be killed. 1.0s catches real pop flashes.
MULTI_BLIND_MIN_DURATION_S = 1.0

# Flash-assist-round threshold (was 3 in the old triple_flash_assist —
# lowered to 2 because 3+ is genuinely rare and 2 captures the "set up two
# kills with one flash effort" shape, which is more honest as a moment).
FLASH_ASSIST_ROUND_THRESHOLD = 2

# Fire weapons — molotov / inferno / incgrenade variants. Used by
# `got_burned_to_death` for fire-weapon victim identification.
FIRE_WEAPONS_PATTERN = ("molotov", "inferno", "incgrenade", "incendiary")


@dataclass(frozen=True)
class HighlightCandidateDetected:
    """One detected highlight, ready for persistence.

    ``context_multiplier`` is filled in by the pipeline after detection (see
    ``parser_worker.parse_match``) so detectors don't need to know about
    weights at all. The persistence layer computes the final
    ``significance_score`` as ``round(base_score * context_multiplier)``.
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
    # Per-detector flag indicating whether this specific event ended its
    # round (the kill brought enemies_alive → 0, or the bomb-detonate/defuse
    # tick was the closing event). Used by the pipeline to set play_weight.
    is_round_ender: bool = False
    # Side ("T" or "CT") that the primary actor was playing on this round —
    # used by the pipeline to look up that team's prior-round streak.
    actor_side: str | None = None


def detect_highlights(
    parsed: ParsedDemo,
    *,
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    friend_steam_ids: set[int],
) -> list[HighlightCandidateDetected]:
    """Run every rule; return all candidates whose primary actor is a friend."""
    round_start_equip = _compute_round_start_equip(parsed)
    out: list[HighlightCandidateDetected] = []
    out += _detect_aces(parsed, rosters, friend_steam_ids)
    out += _detect_multi_kill_within_5s(parsed, rosters, friend_steam_ids)
    out += _detect_clutches(parsed, rounds, rosters, friend_steam_ids, round_start_equip)
    out += _detect_specialty_kills(parsed, rosters, friend_steam_ids)
    out += _detect_awp_multi_frag(parsed, rosters, friend_steam_ids)
    out += _detect_wallbang_multi(parsed, rosters, friend_steam_ids)
    out += _detect_util_heavy_round(parsed, rosters, friend_steam_ids)
    out += _detect_pistol_round_mvp(rounds, rosters, friend_steam_ids)
    out += _detect_clutch_defuse(rounds, rosters, parsed, friend_steam_ids)
    # Category B — only event-level signals. MVP-attribution rows (closer,
    # streak_breaker, round_winning_kill, lead_flip_round, match_point_save)
    # were dropped because MVP is the wrong primitive for "this player won
    # the round" — see design.md trim notes.
    out += _detect_clean_rounds(parsed, rounds, rosters, friend_steam_ids)
    # Category C — lowlights.
    out += _detect_team_kills(parsed, rosters, friend_steam_ids)
    out += _detect_self_kills(parsed, rosters, friend_steam_ids)
    out += _detect_self_flash_then_died(parsed, rosters, friend_steam_ids)
    out += _detect_team_flash_long(parsed, rosters, friend_steam_ids)
    out += _detect_team_damage_high(parsed, rosters, friend_steam_ids)
    out += _detect_got_knifed(parsed, rosters, friend_steam_ids)
    out += _detect_got_burned_to_death(parsed, rosters, friend_steam_ids)
    out += _detect_nade_in_hand_at_death(parsed, rosters, friend_steam_ids)
    out += _detect_zero_damage_round(parsed, rounds, rosters, friend_steam_ids)
    out += _detect_whiffed_awp(parsed, rosters, friend_steam_ids)
    out += _detect_eco_victim(parsed, rosters, friend_steam_ids, round_start_equip)
    # Category D (extra) + Category E (neutrals).
    out += _detect_noscope_kills(parsed, rosters, friend_steam_ids)
    out += _detect_awp_collat(parsed, rosters, friend_steam_ids)
    out += _detect_multi_blind(parsed, rosters, friend_steam_ids)
    out += _detect_flash_assist_round(parsed, rosters, friend_steam_ids)
    out += _detect_knife_fight(parsed, rosters, friend_steam_ids)
    out += _detect_last_second_defuse(rounds, rosters, friend_steam_ids)
    return out


# ---------------------------------------------------------------- detectors


def _detect_aces(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """5-kill rounds. Aces always emit; doubles/triples/quads no longer do.

    We deliberately dropped `double`, `triple`, and `quadkill` from the
    catalog — they're not rare enough to be highlights for a friend group.
    Their aggregate counts still increment on `match_player_stats`.
    """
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
            if len(kills) < 5:
                continue
            kills.sort(key=lambda k: k["tick"])
            out.append(
                HighlightCandidateDetected(
                    type=HighlightType.ACE,
                    polarity="positive",
                    player_steam_id=steam_id,
                    round_number=round_num,
                    tick_start=int(kills[0]["tick"]),
                    tick_end=int(kills[-1]["tick"]),
                    description=f"Ace, round {round_num}",
                    base_score=BASE_SCORES[HighlightType.ACE],
                    actor_side=rosters.get(round_num, {}).get(steam_id),
                )
            )
    return out


def _detect_multi_kill_within_5s(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """3+ kills by one player inside a 5-second sliding window.

    Tiered: emit `multi_kill_N_in_5s` where N is the maximum kills inside
    any sliding window of 320 ticks (5s @ 64 tickrate). One row per
    (player, round) burst; the tier is the largest N reached.
    """
    if parsed.kills is None:
        return []
    by_player: dict[tuple[int, int], list[int]] = defaultdict(list)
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
        best_n = 0
        best_window: tuple[int, int] = (0, 0)
        i = 0
        for j in range(len(ticks)):
            while ticks[j] - ticks[i] > MULTI_KILL_WINDOW_TICKS:
                i += 1
            n = j - i + 1
            if n > best_n:
                best_n = n
                best_window = (ticks[i], ticks[j])
        if best_n < 3:
            continue
        tier = min(best_n, 5)  # 5 is the largest meaningful tier (an ace)
        type_ = f"multi_kill_{tier}_in_5s"
        out.append(
            HighlightCandidateDetected(
                type=type_,
                polarity="positive",
                player_steam_id=steam_id,
                round_number=round_num,
                tick_start=best_window[0],
                tick_end=best_window[1],
                description=f"{tier}K in 5s, round {round_num}",
                base_score=BASE_SCORES[type_],
                actor_side=rosters.get(round_num, {}).get(steam_id),
            )
        )
    return out


def _detect_clutches(
    parsed: ParsedDemo,
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    friends: set[int],
    round_start_equip: dict[tuple[int, int], int],
) -> list[HighlightCandidateDetected]:
    """1vN clutches won. 1v5 always emits; 1v2/1v3/1v4 require `clutch_is_meaningful`.

    The 1v1 clutch was dropped entirely — too common per friend group.
    """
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

            if clutcher is None or clutcher_side is None or clutcher not in friends:
                continue
            if not (2 <= opponents <= 5):
                # 1v1 dropped from catalog.
                continue
            if round_meta.winner_side != clutcher_side:
                # Only emit won clutches.
                break

            # 1v5 always emits; smaller clutches are gated.
            if opponents < 5 and not _clutch_is_meaningful(
                round_meta=round_meta,
                clutcher=clutcher,
                clutcher_side=clutcher_side,
                roster=roster,
                round_start_equip=round_start_equip,
            ):
                break

            type_ = f"clutch_1v{opponents}_won"
            # tick_end is the round-end tick so the replay covers the whole
            # clutch (the clutcher killing the remaining opponents). Falling
            # back to the trigger tick keeps the row valid on older rounds
            # without a recorded end_tick.
            clutch_start_tick = int(k["tick"])
            clutch_end_tick = (
                int(round_meta.end_tick) if round_meta.end_tick is not None else clutch_start_tick
            )
            out.append(
                HighlightCandidateDetected(
                    type=type_,
                    polarity="positive",
                    player_steam_id=clutcher,
                    round_number=round_num,
                    tick_start=clutch_start_tick,
                    tick_end=clutch_end_tick,
                    description=f"1v{opponents} clutch won, round {round_num}",
                    base_score=BASE_SCORES[type_],
                    actor_side=clutcher_side,
                    is_round_ender=True,
                )
            )
            break
    return out


def _clutch_is_meaningful(
    *,
    round_meta: RoundMeta,
    clutcher: int,
    clutcher_side: str,
    roster: dict[int, str],
    round_start_equip: dict[tuple[int, int], int],
) -> bool:
    """Gate for 1v2/1v3/1v4 clutch highlights — see design.md D2.

    Holds when any of:
      * Overtime (round_number > 24);
      * Eco/half-buy clutcher (< 2000) vs full-buy opponents (avg > 3500);
      * Late regulation (round >= 12) AND close score (|gap| <= 2).
    """
    if round_meta.round_number > OVERTIME_ROUND_THRESHOLD:
        return True

    score_gap = abs(round_meta.t_score_before - round_meta.ct_score_before)
    if round_meta.round_number >= LATE_ROUND_THRESHOLD and score_gap <= CLOSE_SCORE_GAP:
        return True

    clutcher_equip = round_start_equip.get((round_meta.round_number, clutcher))
    if clutcher_equip is None or clutcher_equip >= ECO_EQUIP_CEILING:
        return False

    opponent_side = "CT" if clutcher_side == "T" else "T"
    opponent_ids = [sid for sid, side in roster.items() if side == opponent_side]
    opp_equips = [
        round_start_equip[(round_meta.round_number, sid)]
        for sid in opponent_ids
        if (round_meta.round_number, sid) in round_start_equip
    ]
    if not opp_equips:
        return False
    avg_opp = sum(opp_equips) / len(opp_equips)
    return avg_opp > FULL_BUY_EQUIP_FLOOR


def _detect_specialty_kills(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Knife kills, grenade kills, smoke kills — one row per kill."""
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
        elif (
            weapon in ("hegrenade", "he")
            or "molotov" in weapon
            or "incendiary" in weapon
            or "inferno" in weapon
        ):
            type_ = "grenade_kill"
        elif row.get("thrusmoke") or row.get("through_smoke"):
            type_ = "smoke_kill"

        if type_ is None:
            continue
        out.append(
            HighlightCandidateDetected(
                type=type_,
                polarity="positive",
                player_steam_id=attacker,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"{type_.replace('_', ' ').title()}, round {round_num}",
                base_score=BASE_SCORES[type_],
                actor_side=rosters.get(round_num, {}).get(attacker),
            )
        )
    return out


def _detect_awp_multi_frag(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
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
                type=HighlightType.AWP_MULTI_FRAG,
                polarity="positive",
                player_steam_id=steam_id,
                round_number=round_num,
                tick_start=ticks[0],
                tick_end=ticks[-1],
                description=f"{len(ticks)} AWP kills, round {round_num}",
                base_score=BASE_SCORES[HighlightType.AWP_MULTI_FRAG],
                actor_side=rosters.get(round_num, {}).get(steam_id),
            )
        )
    return out


def _detect_wallbang_multi(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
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
                type=HighlightType.WALLBANG_MULTI,
                polarity="positive",
                player_steam_id=steam_id,
                round_number=round_num,
                tick_start=ticks[0],
                tick_end=ticks[-1],
                description=f"{len(ticks)} wallbang kills, round {round_num}",
                base_score=BASE_SCORES[HighlightType.WALLBANG_MULTI],
                actor_side=rosters.get(round_num, {}).get(steam_id),
            )
        )
    return out


def _detect_util_heavy_round(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Rounds where a friend dealt 50+ damage from grenades (HE+molotov)."""
    if parsed.damages is None:
        return []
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
        if (
            "hegrenade" not in weapon
            and "molotov" not in weapon
            and "incendiary" not in weapon
            and "inferno" not in weapon
        ):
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
                type=HighlightType.UTIL_HEAVY_ROUND,
                polarity="positive",
                player_steam_id=steam_id,
                round_number=round_num,
                tick_start=start,
                tick_end=end,
                description=f"{total} util damage, round {round_num}",
                base_score=BASE_SCORES[HighlightType.UTIL_HEAVY_ROUND],
                actor_side=rosters.get(round_num, {}).get(steam_id),
            )
        )
    return out


def _detect_pistol_round_mvp(
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Pistol round MVPs (round 1, 13, 25, 31) by a registered friend."""
    out: list[HighlightCandidateDetected] = []
    for r in rounds:
        if r.round_number not in PISTOL_ROUND_NUMBERS:
            continue
        if r.mvp_steam_id is None or r.mvp_steam_id not in friends:
            continue
        # Use the round's actual tick bounds so the replay loads the right
        # slice. Previously tick_start=0 would point at the demo origin,
        # which on round 13/25/31 is a different round entirely.
        if r.start_tick is None or r.end_tick is None:
            # Old demos / awpy schema drift: fall back to a relative span.
            # The replay loader can't show the right round but the row is
            # still valid in lists / leaderboards.
            tick_start = 0
            tick_end = int(r.duration_seconds or 0) * 64
        else:
            tick_start = r.start_tick
            tick_end = r.end_tick
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.PISTOL_ROUND_MVP,
                polarity="positive",
                player_steam_id=r.mvp_steam_id,
                round_number=r.round_number,
                tick_start=tick_start,
                tick_end=tick_end,
                description=f"Pistol round MVP, round {r.round_number}",
                base_score=BASE_SCORES[HighlightType.PISTOL_ROUND_MVP],
                actor_side=rosters.get(r.round_number, {}).get(r.mvp_steam_id),
            )
        )
    return out


def _detect_clutch_defuse(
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
        if deaths.get("CT", 0) < 4:
            continue
        dead_cts = {int(k["victim"]) for k in kills if k["victim_side"] == "CT"}
        survivors = ct_roster - dead_cts
        if len(survivors) != 1:
            continue
        defuser = next(iter(survivors))
        if defuser not in friends:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.CLUTCH_DEFUSE,
                polarity="positive",
                player_steam_id=defuser,
                round_number=round_num,
                tick_start=int(r.bomb_plant_tick or 0),
                tick_end=int(r.defuse_tick or r.bomb_plant_tick or 0),
                description=f"Clutch defuse, round {round_num}",
                base_score=BASE_SCORES[HighlightType.CLUTCH_DEFUSE],
                actor_side="CT",
                is_round_ender=True,
            )
        )
    return out


# -------------------------- Category B (event-level round-performance only)
# Only `clean_round` survives the trim — it's the one round-level signal with
# unambiguous per-player attribution (alive + ≥3 kills + 0 dmg taken).
# closer / streak_breaker / round_winning_kill / lead_flip_round /
# match_point_save were dropped — MVP-attribution turned out unreliable;
# their job is now done by the existing event detectors weighted by the
# stakes layer (see weights.py).


def _detect_clean_rounds(
    parsed: ParsedDemo,
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend was alive at round end, got 3+ kills, took 0 HP damage.

    "Alive at round end" = friend never appears as a victim in any kill in
    this round. "0 damage taken" = no `damages` row with victim=friend and
    attacker != friend (self-damage from own grenades doesn't disqualify).
    """
    if parsed.kills is None:
        return []
    kills_by_round_friend: dict[tuple[int, int], list[int]] = defaultdict(list)
    victims_per_round: dict[int, set[int]] = defaultdict(set)

    for row in parsed.kills.iter_rows(named=True):
        round_num = _int(row.get("round_num"))
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        tick = _int(row.get("tick"))
        if round_num is None or tick is None:
            continue
        if victim is not None:
            victims_per_round[round_num].add(victim)
        if attacker is None or attacker == victim or attacker not in friends:
            continue
        kills_by_round_friend[(round_num, attacker)].append(tick)

    dmg_taken: dict[tuple[int, int], int] = defaultdict(int)
    if parsed.damages is not None:
        dmg_col = _pick(parsed.damages, "dmg_health_real", "dmg_health", "damage", "hp_damage")
        if dmg_col is not None:
            for row in parsed.damages.iter_rows(named=True):
                round_num = _int(row.get("round_num"))
                attacker = _int(row.get("attacker_steamid"))
                victim = _int(row.get("victim_steamid"))
                if round_num is None or victim is None or victim not in friends:
                    continue
                if attacker is not None and attacker == victim:
                    continue  # self-damage doesn't disqualify
                dmg_taken[(round_num, victim)] += int(row.get(dmg_col) or 0)

    out: list[HighlightCandidateDetected] = []
    for (round_num, friend), kill_ticks in kills_by_round_friend.items():
        if len(kill_ticks) < 3:
            continue
        if friend in victims_per_round.get(round_num, set()):
            continue
        if dmg_taken.get((round_num, friend), 0) > 0:
            continue
        kill_ticks.sort()
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.CLEAN_ROUND,
                polarity="positive",
                player_steam_id=friend,
                round_number=round_num,
                tick_start=kill_ticks[0],
                tick_end=kill_ticks[-1],
                description=f"Clean round ({len(kill_ticks)}K, 0 dmg taken), round {round_num}",
                base_score=BASE_SCORES[HighlightType.CLEAN_ROUND],
                actor_side=rosters.get(round_num, {}).get(friend),
            )
        )
    return out


# --------------------------------------------------- Category C (lowlights)


def _detect_team_kills(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend killed a teammate (friendly fire — reduced in Premier but possible)."""
    if parsed.kills is None:
        return []
    out: list[HighlightCandidateDetected] = []
    for row in parsed.kills.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if attacker is None or victim is None or attacker == victim:
            continue
        if attacker not in friends or round_num is None or tick is None:
            continue
        roster = rosters.get(round_num, {})
        if roster.get(attacker) != roster.get(victim) or roster.get(attacker) is None:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.TEAM_KILL,
                polarity="lowlight",
                player_steam_id=attacker,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"Team kill, round {round_num}",
                base_score=BASE_SCORES[HighlightType.TEAM_KILL],
                actor_side=roster.get(attacker),
            )
        )
    return out


def _detect_self_kills(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Self-frags split into self_kill_grenade (own nade) and self_kill_fall (world).

    Both share the same trigger shape — ``attacker_steamid == victim_steamid``
    or no attacker — but emit different types so the UI can render the
    cooked-HE / molly-feet bounce-back case differently from the
    fell-off-the-map case.
    """
    if parsed.kills is None:
        return []
    out: list[HighlightCandidateDetected] = []
    for row in parsed.kills.iter_rows(named=True):
        victim = _int(row.get("victim_steamid"))
        if victim is None or victim not in friends:
            continue
        attacker = _int(row.get("attacker_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if round_num is None or tick is None:
            continue
        weapon = (row.get("weapon") or "").lower()

        type_: str | None = None
        # Self-kill: attacker == victim and the killing weapon is a grenade.
        if attacker == victim and any(g in weapon for g in GRENADE_WEAPONS):
            type_ = "self_kill_grenade"
        # World / fall damage: the killing weapon must look world-y AND
        # either there's no attacker (some fall deaths) or the attacker is
        # self (auto-attributed falls). Without the weapon guard, bomb
        # explosions (attacker=None, weapon="planted_c4") get misclassified
        # as self-frags.
        elif weapon in WORLD_WEAPONS and (attacker is None or attacker == victim):
            type_ = "self_kill_fall"

        if type_ is None:
            continue
        out.append(
            HighlightCandidateDetected(
                type=type_,
                polarity="lowlight",
                player_steam_id=victim,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"{type_.replace('_', ' ').title()}, round {round_num}",
                base_score=BASE_SCORES[type_],
                actor_side=rosters.get(round_num, {}).get(victim),
            )
        )
    return out


def _detect_self_flash_then_died(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend self-flashed for ≥2s, then died to an opponent within 3s.

    Plain self-flashes (no death) are NOT emitted — pros use them for
    intentional popflashes. Only the death-while-blind variant is funny.
    """
    if parsed.flashes is None or parsed.kills is None:
        return []
    if "blind_duration" not in parsed.flashes.columns:
        return []
    # Build a (friend → list of self-flash ticks with duration) index.
    self_flashes: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for row in parsed.flashes.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("flashed_steamid"))
        tick = _int(row.get("tick"))
        round_num = _int(row.get("round_num"))
        duration = row.get("blind_duration")
        if attacker is None or victim is None or attacker != victim:
            continue
        if attacker not in friends or tick is None or round_num is None:
            continue
        if duration is None or float(duration) < SELF_FLASH_MIN_DURATION_S:
            continue
        self_flashes[attacker].append((tick, round_num))

    if not self_flashes:
        return []
    # Index deaths by victim.
    deaths_by_victim: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        victim = _int(row.get("victim_steamid"))
        attacker = _int(row.get("attacker_steamid"))
        tick = _int(row.get("tick"))
        round_num = _int(row.get("round_num"))
        if victim is None or tick is None or round_num is None:
            continue
        deaths_by_victim[victim].append(
            {"tick": tick, "attacker": attacker, "round_num": round_num}
        )

    out: list[HighlightCandidateDetected] = []
    emitted: set[tuple[int, int]] = set()  # (friend, round_num) — one per round
    for friend, flashes in self_flashes.items():
        for flash_tick, round_num in flashes:
            if (friend, round_num) in emitted:
                continue
            roster = rosters.get(round_num, {})
            for death in deaths_by_victim.get(friend, []):
                if death["round_num"] != round_num:
                    continue
                death_tick = int(death["tick"])
                if not (flash_tick <= death_tick <= flash_tick + SELF_FLASH_DEATH_WINDOW_TICKS):
                    continue
                killer = death["attacker"]
                # Killer must be an opponent (different side, not the friend).
                if killer is None or killer == friend:
                    continue
                if roster.get(killer) == roster.get(friend):
                    continue  # teammate kill — handled elsewhere
                out.append(
                    HighlightCandidateDetected(
                        type=HighlightType.SELF_FLASH_THEN_DIED,
                        polarity="lowlight",
                        player_steam_id=friend,
                        round_number=round_num,
                        tick_start=flash_tick,
                        tick_end=death_tick,
                        description=f"Self-flashed, died blind, round {round_num}",
                        base_score=BASE_SCORES[HighlightType.SELF_FLASH_THEN_DIED],
                        actor_side=roster.get(friend),
                    )
                )
                emitted.add((friend, round_num))
                break
    return out


def _detect_team_flash_long(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend flashed a teammate for ≥3s. Skip self-flashes (handled separately)."""
    if parsed.flashes is None or "blind_duration" not in parsed.flashes.columns:
        return []
    out: list[HighlightCandidateDetected] = []
    for row in parsed.flashes.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("flashed_steamid"))
        tick = _int(row.get("tick"))
        round_num = _int(row.get("round_num"))
        duration = row.get("blind_duration")
        if attacker is None or victim is None or attacker == victim:
            continue
        if attacker not in friends or tick is None or round_num is None:
            continue
        if duration is None or float(duration) < TEAM_FLASH_LONG_MIN_DURATION_S:
            continue
        roster = rosters.get(round_num, {})
        if roster.get(attacker) != roster.get(victim) or roster.get(attacker) is None:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.TEAM_FLASH_LONG,
                polarity="lowlight",
                player_steam_id=attacker,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"Long team flash ({float(duration):.1f}s), round {round_num}",
                base_score=BASE_SCORES[HighlightType.TEAM_FLASH_LONG],
                actor_side=roster.get(attacker),
            )
        )
    return out


def _detect_team_damage_high(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend dealt ≥80 HP damage to teammates in a single round (no team-kill).

    If the friend's team damage led to a team-kill, `_detect_team_kills`
    already covers it; this detector adds the case where damage is heavy but
    nobody died from it.
    """
    if parsed.damages is None:
        return []
    dmg_col = _pick(parsed.damages, "dmg_health_real", "dmg_health", "damage", "hp_damage")
    if dmg_col is None:
        return []

    # First pass: identify (round, friend) pairs that already produced a
    # team-kill so we don't double-count.
    team_kill_keys: set[tuple[int, int]] = set()
    if parsed.kills is not None:
        for row in parsed.kills.iter_rows(named=True):
            attacker = _int(row.get("attacker_steamid"))
            victim = _int(row.get("victim_steamid"))
            round_num = _int(row.get("round_num"))
            if attacker is None or victim is None or attacker == victim:
                continue
            if attacker not in friends or round_num is None:
                continue
            roster = rosters.get(round_num, {})
            if roster.get(attacker) == roster.get(victim) and roster.get(attacker) is not None:
                team_kill_keys.add((round_num, attacker))

    totals: dict[tuple[int, int], int] = defaultdict(int)
    first_tick: dict[tuple[int, int], int] = {}
    last_tick: dict[tuple[int, int], int] = {}
    for row in parsed.damages.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if attacker is None or victim is None or attacker == victim:
            continue
        if attacker not in friends or round_num is None or tick is None:
            continue
        roster = rosters.get(round_num, {})
        if roster.get(attacker) != roster.get(victim) or roster.get(attacker) is None:
            continue
        amount = int(row.get(dmg_col) or 0)
        if amount <= 0:
            continue
        key = (round_num, attacker)
        totals[key] += amount
        first_tick.setdefault(key, tick)
        last_tick[key] = tick

    out: list[HighlightCandidateDetected] = []
    for key, total in totals.items():
        if total < TEAM_DAMAGE_HIGH_THRESHOLD:
            continue
        if key in team_kill_keys:
            continue
        round_num, friend = key
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.TEAM_DAMAGE_HIGH,
                polarity="lowlight",
                player_steam_id=friend,
                round_number=round_num,
                tick_start=first_tick[key],
                tick_end=last_tick[key],
                description=f"{total} team damage, round {round_num}",
                base_score=BASE_SCORES[HighlightType.TEAM_DAMAGE_HIGH],
                actor_side=rosters.get(round_num, {}).get(friend),
            )
        )
    return out


def _detect_got_knifed(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend was knifed by an opponent (inverse of knife_kill).

    Friend-filter applies to ``victim_steamid``, not attacker.
    """
    if parsed.kills is None:
        return []
    out: list[HighlightCandidateDetected] = []
    for row in parsed.kills.iter_rows(named=True):
        victim = _int(row.get("victim_steamid"))
        attacker = _int(row.get("attacker_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if victim is None or victim not in friends:
            continue
        if attacker is None or attacker == victim or round_num is None or tick is None:
            continue
        weapon = (row.get("weapon") or "").lower()
        if "knife" not in weapon and weapon != "bayonet":
            continue
        # Must be an opponent — friendly fire knife kills are already
        # logged as `team_kill`.
        roster = rosters.get(round_num, {})
        if roster.get(attacker) == roster.get(victim) and roster.get(attacker) is not None:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.GOT_KNIFED,
                polarity="lowlight",
                player_steam_id=victim,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"Got knifed, round {round_num}",
                base_score=BASE_SCORES[HighlightType.GOT_KNIFED],
                actor_side=roster.get(victim),
            )
        )
    return out


def _detect_got_burned_to_death(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend died to an enemy fire grenade (molotov / inferno / incgrenade).

    The kill row's ``weapon`` is the killing-blow weapon, so if a friend's
    death weapon is a fire grenade, the fire was what dropped them — not a
    follow-up gun shot. Same friend-filter inversion as ``got_knifed``:
    applies to victim_steamid.
    """
    if parsed.kills is None:
        return []
    out: list[HighlightCandidateDetected] = []
    for row in parsed.kills.iter_rows(named=True):
        victim = _int(row.get("victim_steamid"))
        if victim is None or victim not in friends:
            continue
        attacker = _int(row.get("attacker_steamid"))
        if attacker is None or attacker == victim:
            # Self-frags are handled by `self_kill_grenade`.
            continue
        weapon = (row.get("weapon") or "").lower()
        if not any(g in weapon for g in FIRE_WEAPONS_PATTERN):
            continue
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if round_num is None or tick is None:
            continue
        roster = rosters.get(round_num, {})
        # Friendly-fire molly is `team_kill`, not this.
        if roster.get(attacker) == roster.get(victim) and roster.get(attacker) is not None:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.GOT_BURNED_TO_DEATH,
                polarity="lowlight",
                player_steam_id=victim,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"Burned to death, round {round_num}",
                base_score=BASE_SCORES[HighlightType.GOT_BURNED_TO_DEATH],
                actor_side=roster.get(victim),
            )
        )
    return out


def _detect_nade_in_hand_at_death(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend killed by an enemy while holding an unthrown grenade.

    Requires per-tick ``active_weapon`` to be exposed in the ticks DataFrame.
    The current parser doesn't extract this — the detector returns no rows
    until ``active_weapon`` lands in ``EXTRA_PLAYER_PROPS`` (a follow-up).
    """
    if parsed.ticks is None or parsed.kills is None:
        return []
    active_col = _pick(parsed.ticks, "active_weapon", "active_weapon_name", "weapon")
    if active_col is None:
        return []
    # If we ever wire this on, it would need: friend at death tick has
    # active_weapon in GRENADE_WEAPONS, and no grenades_df row exists for
    # friend in the round. Until the column lands we short-circuit.
    return []


def _detect_zero_damage_round(
    parsed: ParsedDemo,
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend alive ≥45s of the round, did 0 damage.

    Tick-window proxy for "alive ≥45s": the round's start tick is the
    minimum kill tick in the round (close enough); the friend's death tick
    is taken from the kills DataFrame (or treated as alive at round end if
    they never appear as victim).
    """
    if parsed.kills is None:
        return []
    # Build per-round (first tick, last tick) windows from kills.
    round_first_tick: dict[int, int] = {}
    round_last_tick: dict[int, int] = {}
    deaths: dict[tuple[int, int], int] = {}  # (round, friend) → death tick
    for row in parsed.kills.iter_rows(named=True):
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        victim = _int(row.get("victim_steamid"))
        if round_num is None or tick is None:
            continue
        if round_num not in round_first_tick or tick < round_first_tick[round_num]:
            round_first_tick[round_num] = tick
        if round_num not in round_last_tick or tick > round_last_tick[round_num]:
            round_last_tick[round_num] = tick
        if victim is not None and victim in friends:
            key = (round_num, victim)
            if key not in deaths or tick < deaths[key]:
                deaths[key] = tick

    # Per-friend damage dealt in each round.
    damage_dealt: dict[tuple[int, int], int] = defaultdict(int)
    if parsed.damages is not None:
        dmg_col = _pick(parsed.damages, "dmg_health_real", "dmg_health", "damage", "hp_damage")
        if dmg_col is not None:
            for row in parsed.damages.iter_rows(named=True):
                attacker = _int(row.get("attacker_steamid"))
                victim = _int(row.get("victim_steamid"))
                round_num = _int(row.get("round_num"))
                if attacker is None or attacker == victim or attacker not in friends:
                    continue
                if round_num is None:
                    continue
                damage_dealt[(round_num, attacker)] += int(row.get(dmg_col) or 0)

    out: list[HighlightCandidateDetected] = []
    for r in rounds:
        roster = rosters.get(r.round_number, {})
        round_start = round_first_tick.get(r.round_number)
        round_end = round_last_tick.get(r.round_number)
        if round_start is None or round_end is None:
            continue
        for friend in friends:
            if friend not in roster:
                continue
            if damage_dealt.get((r.round_number, friend), 0) > 0:
                continue
            death_tick = deaths.get((r.round_number, friend))
            if death_tick is None:
                # Alive at round end — qualifies if round itself was long enough.
                alive_ticks = round_end - round_start
            else:
                alive_ticks = death_tick - round_start
            if alive_ticks < ZERO_DAMAGE_MIN_ALIVE_TICKS:
                continue
            tick_end = death_tick if death_tick is not None else round_end
            out.append(
                HighlightCandidateDetected(
                    type=HighlightType.ZERO_DAMAGE_ROUND,
                    polarity="lowlight",
                    player_steam_id=friend,
                    round_number=r.round_number,
                    tick_start=round_start,
                    tick_end=tick_end,
                    description=f"0 damage in {alive_ticks // 64}s, round {r.round_number}",
                    base_score=BASE_SCORES[HighlightType.ZERO_DAMAGE_ROUND],
                    actor_side=roster.get(friend),
                )
            )
    return out


def _detect_whiffed_awp(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend fired ≥3 AWP shots in a round and landed 0 hits with the AWP."""
    if parsed.shots is None:
        return []
    weapon_col = _pick(parsed.shots, "weapon", "weapon_name")
    if weapon_col is None:
        return []
    awp_shots: dict[tuple[int, int], list[int]] = defaultdict(list)
    for row in parsed.shots.iter_rows(named=True):
        attacker = _int(row.get("player_steamid") or row.get("attacker_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        weapon = (row.get(weapon_col) or "").lower()
        if attacker is None or attacker not in friends:
            continue
        if round_num is None or tick is None or weapon != "awp":
            continue
        awp_shots[(round_num, attacker)].append(tick)

    if not awp_shots:
        return []

    # AWP hits per (round, friend).
    awp_hits: set[tuple[int, int]] = set()
    if parsed.damages is not None:
        for row in parsed.damages.iter_rows(named=True):
            attacker = _int(row.get("attacker_steamid"))
            round_num = _int(row.get("round_num"))
            weapon = (row.get("weapon") or "").lower()
            if attacker is None or attacker not in friends or weapon != "awp":
                continue
            if round_num is None:
                continue
            awp_hits.add((round_num, attacker))

    out: list[HighlightCandidateDetected] = []
    for key, ticks in awp_shots.items():
        if len(ticks) < WHIFFED_AWP_MIN_SHOTS:
            continue
        if key in awp_hits:
            continue
        round_num, friend = key
        ticks.sort()
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.WHIFFED_AWP,
                polarity="lowlight",
                player_steam_id=friend,
                round_number=round_num,
                tick_start=ticks[0],
                tick_end=ticks[-1],
                description=f"Whiffed {len(ticks)} AWP shots, round {round_num}",
                base_score=BASE_SCORES[HighlightType.WHIFFED_AWP],
                actor_side=rosters.get(round_num, {}).get(friend),
            )
        )
    return out


def _detect_eco_victim(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
    round_start_equip: dict[tuple[int, int], int],
) -> list[HighlightCandidateDetected]:
    """Friend (full buy) killed by an attacker on eco using a pistol.

    Friend-filter applies to the victim. Captures the "I had AK + armor +
    util and got dome'd by a guy with a Glock" moment.
    """
    if parsed.kills is None:
        return []
    out: list[HighlightCandidateDetected] = []
    for row in parsed.kills.iter_rows(named=True):
        victim = _int(row.get("victim_steamid"))
        attacker = _int(row.get("attacker_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if victim is None or victim not in friends:
            continue
        if attacker is None or attacker == victim or round_num is None or tick is None:
            continue
        weapon = (row.get("weapon") or "").lower()
        if weapon not in PISTOL_WEAPONS:
            continue
        roster = rosters.get(round_num, {})
        if roster.get(attacker) == roster.get(victim):
            continue  # team-kill, handled elsewhere
        victim_equip = round_start_equip.get((round_num, victim))
        attacker_equip = round_start_equip.get((round_num, attacker))
        if victim_equip is None or attacker_equip is None:
            continue
        if victim_equip < ECO_VICTIM_VICTIM_EQUIP_FLOOR:
            continue
        if attacker_equip >= ECO_VICTIM_ATTACKER_EQUIP_CEILING:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.ECO_VICTIM,
                polarity="lowlight",
                player_steam_id=victim,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"Eco-fragged with pistol, round {round_num}",
                base_score=BASE_SCORES[HighlightType.ECO_VICTIM],
                actor_side=roster.get(victim),
            )
        )
    return out


# ---------------------------------- Category D extra + Category E neutrals


def _detect_awp_collat(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """AWP one-bullet double: two AWP kills by the same attacker within ~4 ticks.

    Per CS2 mechanics, the AWP can't fire twice in 4 ticks — so two AWP kills
    inside that window must have come from a single bullet penetrating one
    player into another. At least one kill row should carry
    ``penetrated == true``; if neither does, we still emit (some awpy
    versions don't flag both rows consistently).
    """
    if parsed.kills is None:
        return []
    awp_kills: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        weapon = (row.get("weapon") or "").lower()
        if attacker is None or victim is None or attacker == victim or attacker not in friends:
            continue
        if weapon != "awp" or round_num is None or tick is None:
            continue
        awp_kills[(round_num, attacker)].append(
            {"tick": tick, "penetrated": bool(row.get("penetrated"))}
        )

    out: list[HighlightCandidateDetected] = []
    emitted: set[tuple[int, int]] = set()
    for (round_num, attacker), kills in awp_kills.items():
        kills.sort(key=lambda k: int(k["tick"]))
        for i in range(len(kills) - 1):
            t0 = int(kills[i]["tick"])
            t1 = int(kills[i + 1]["tick"])
            if t1 - t0 > AWP_COLLAT_TICK_WINDOW:
                continue
            if not (kills[i]["penetrated"] or kills[i + 1]["penetrated"]):
                # Suspicious — could be awpy double-event noise. Skip.
                continue
            if (round_num, attacker) in emitted:
                continue
            out.append(
                HighlightCandidateDetected(
                    type=HighlightType.AWP_COLLAT,
                    polarity="positive",
                    player_steam_id=attacker,
                    round_number=round_num,
                    tick_start=t0,
                    tick_end=t1,
                    description=f"AWP one-bullet double, round {round_num}",
                    base_score=BASE_SCORES[HighlightType.AWP_COLLAT],
                    actor_side=rosters.get(round_num, {}).get(attacker),
                )
            )
            emitted.add((round_num, attacker))
            break
    return out


def _detect_noscope_kills(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """AWP / SSG kill without scoping in.

    Pure mechanical moment — the awpy column is ``noscope`` (sometimes
    ``no_scope`` on older schemas, so we check both). One row per kill.
    """
    if parsed.kills is None:
        return []
    out: list[HighlightCandidateDetected] = []
    for row in parsed.kills.iter_rows(named=True):
        if not (row.get("noscope") or row.get("no_scope")):
            continue
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if attacker is None or attacker == victim or attacker not in friends:
            continue
        if round_num is None or tick is None:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.NOSCOPE_KILL,
                polarity="positive",
                player_steam_id=attacker,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"Noscope kill, round {round_num}",
                base_score=BASE_SCORES[HighlightType.NOSCOPE_KILL],
                actor_side=rosters.get(round_num, {}).get(attacker),
            )
        )
    return out


def _detect_multi_blind(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """A single flash that blinded 2+ enemies for ≥1s each.

    A flash that detonates produces one ``player_blind`` row per affected
    player at the same tick (with per-player ``blind_duration`` reflecting
    where they were facing). Group rows by (attacker, round, tick) — one
    grouping == one thrown flash — and count distinct enemy victims who
    were blinded for at least ``MULTI_BLIND_MIN_DURATION_S``. Teammate
    blinds don't count (those are ``team_flash_long`` material).
    """
    if parsed.flashes is None or "blind_duration" not in parsed.flashes.columns:
        return []

    groups: dict[tuple[int, int, int], list[tuple[int, float]]] = defaultdict(list)
    for row in parsed.flashes.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("flashed_steamid"))
        tick = _int(row.get("tick"))
        round_num = _int(row.get("round_num"))
        duration = row.get("blind_duration")
        if attacker is None or victim is None or attacker == victim:
            continue
        if attacker not in friends or tick is None or round_num is None:
            continue
        if duration is None or float(duration) < MULTI_BLIND_MIN_DURATION_S:
            continue
        roster = rosters.get(round_num, {})
        if roster.get(attacker) == roster.get(victim) and roster.get(attacker) is not None:
            continue  # teammate blind, not what we're after
        groups[(attacker, round_num, tick)].append((victim, float(duration)))

    out: list[HighlightCandidateDetected] = []
    for (attacker, round_num, tick), blinds in groups.items():
        # De-duplicate victims (defensive — shouldn't be any in awpy output,
        # but if a flash effect re-triggers per-tick we count each player once).
        unique_victims = {v for v, _d in blinds}
        if len(unique_victims) < 2:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.MULTI_BLIND,
                polarity="positive",
                player_steam_id=attacker,
                round_number=round_num,
                tick_start=tick,
                tick_end=tick,
                description=f"Flashed {len(unique_victims)} enemies, round {round_num}",
                base_score=BASE_SCORES[HighlightType.MULTI_BLIND],
                actor_side=rosters.get(round_num, {}).get(attacker),
            )
        )
    return out


def _detect_flash_assist_round(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Friend got 2+ flash-assisted kills in one round.

    awpy marks flash-assisted kills via ``assistedflash=true`` on the kill
    row, with ``assister_steamid`` pointing at the flasher. We attribute the
    highlight to the flasher. Threshold of 2 (was 3) — 3+ assists is rare
    enough that requiring it leaves the "I set up two kills with one flash
    sequence" moment uncredited, which is the more common shareable shape.
    """
    if parsed.kills is None:
        return []
    counts: dict[tuple[int, int], list[int]] = defaultdict(list)
    for row in parsed.kills.iter_rows(named=True):
        if not row.get("assistedflash"):
            continue
        assister = _int(row.get("assister_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if assister is None or assister not in friends:
            continue
        if round_num is None or tick is None:
            continue
        counts[(round_num, assister)].append(tick)

    out: list[HighlightCandidateDetected] = []
    for (round_num, assister), ticks in counts.items():
        if len(ticks) < FLASH_ASSIST_ROUND_THRESHOLD:
            continue
        ticks.sort()
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.FLASH_ASSIST_ROUND,
                polarity="positive",
                player_steam_id=assister,
                round_number=round_num,
                tick_start=ticks[0],
                tick_end=ticks[-1],
                description=f"{len(ticks)} flash-assisted kills, round {round_num}",
                base_score=BASE_SCORES[HighlightType.FLASH_ASSIST_ROUND],
                actor_side=rosters.get(round_num, {}).get(assister),
            )
        )
    return out


def _detect_knife_fight(
    parsed: ParsedDemo,
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Two players exchanged knife damage within 4s; one survives, one dies.

    Neutral polarity — the survivor is credited as the primary actor. (The
    victim's lowlight is already covered by ``got_knifed``.)
    """
    if parsed.damages is None or parsed.kills is None:
        return []
    # Per (round, attacker→victim) earliest knife damage tick.
    knife_dmg: dict[tuple[int, int, int], int] = {}
    for row in parsed.damages.iter_rows(named=True):
        weapon = (row.get("weapon") or "").lower()
        if "knife" not in weapon and weapon != "bayonet":
            continue
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if attacker is None or victim is None or attacker == victim or round_num is None or tick is None:
            continue
        dmg_key = (round_num, attacker, victim)
        if dmg_key not in knife_dmg or tick < knife_dmg[dmg_key]:
            knife_dmg[dmg_key] = tick

    # Knife-kill rows: round, attacker, victim, tick.
    knife_kills: list[tuple[int, int, int, int]] = []
    for row in parsed.kills.iter_rows(named=True):
        weapon = (row.get("weapon") or "").lower()
        if "knife" not in weapon and weapon != "bayonet":
            continue
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        round_num = _int(row.get("round_num"))
        tick = _int(row.get("tick"))
        if attacker is None or victim is None or round_num is None or tick is None:
            continue
        knife_kills.append((round_num, attacker, victim, tick))

    out: list[HighlightCandidateDetected] = []
    emitted: set[tuple[int, int]] = set()  # (round, survivor)
    for round_num, attacker, victim, tick in knife_kills:
        # Only fire when at least one participant is a friend (we don't log
        # two strangers slap-fighting).
        if attacker not in friends and victim not in friends:
            continue
        # Did the victim ever land a knife hit on the attacker around the same
        # window? That's the "mutual" condition.
        victim_dmg_tick = knife_dmg.get((round_num, victim, attacker))
        if victim_dmg_tick is None:
            continue
        if abs(victim_dmg_tick - tick) > KNIFE_FIGHT_TICK_WINDOW:
            continue
        if attacker not in friends:
            # Survivor is not a friend; we don't emit a positive-shape neutral
            # for a non-friend, but we don't emit at all here — the victim's
            # got_knifed already covers the friend's side.
            continue
        key = (round_num, attacker)
        if key in emitted:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.KNIFE_FIGHT,
                polarity="neutral",
                player_steam_id=attacker,
                round_number=round_num,
                tick_start=min(victim_dmg_tick, tick),
                tick_end=max(victim_dmg_tick, tick),
                description=f"Knife fight won, round {round_num}",
                base_score=BASE_SCORES[HighlightType.KNIFE_FIGHT],
                actor_side=rosters.get(round_num, {}).get(attacker),
            )
        )
        emitted.add(key)
    return out


def _detect_last_second_defuse(
    rounds: list[RoundMeta],
    rosters: dict[int, dict[int, str]],
    friends: set[int],
) -> list[HighlightCandidateDetected]:
    """Bomb defused with <2 seconds of fuse remaining.

    Uses ``RoundMeta.defuse_time_remaining_seconds`` (already populated by
    ``compute_round_meta``). Credited to the defuser if we can identify them
    as the lone CT alive or as MVP; otherwise to the round MVP.
    """
    out: list[HighlightCandidateDetected] = []
    for r in rounds:
        if r.win_type != "defuse" or r.defuse_time_remaining_seconds is None:
            continue
        if r.defuse_time_remaining_seconds * 64 > LAST_SECOND_DEFUSE_MAX_REMAINING_TICKS:
            continue
        # Credit MVP — the defuser is most often the MVP of a defuse round.
        if r.mvp_steam_id is None or r.mvp_steam_id not in friends:
            continue
        out.append(
            HighlightCandidateDetected(
                type=HighlightType.LAST_SECOND_DEFUSE,
                polarity="neutral",
                player_steam_id=r.mvp_steam_id,
                round_number=r.round_number,
                tick_start=int(r.bomb_plant_tick or 0),
                tick_end=int(r.defuse_tick or r.bomb_plant_tick or 0),
                description=(
                    f"Defuse with {r.defuse_time_remaining_seconds:.1f}s left, "
                    f"round {r.round_number}"
                ),
                base_score=BASE_SCORES[HighlightType.LAST_SECOND_DEFUSE],
                actor_side=rosters.get(r.round_number, {}).get(r.mvp_steam_id),
                is_round_ender=True,
            )
        )
    return out


# ------------------------------------------------------------------ helpers


def _compute_round_start_equip(parsed: ParsedDemo) -> dict[tuple[int, int], int]:
    """Build a ``(round, steam_id) -> equip_value`` lookup from ticks.

    Used by ``_clutch_is_meaningful``. Returns an empty dict if the data
    isn't available (e.g. tests with no ticks DataFrame).
    """
    if parsed.ticks is None:
        return {}
    ticks = parsed.ticks
    state_col = _pick(
        ticks,
        "round_start_equip_value",
        "current_equip_value",
        "equip_value",
        "equipment_value",
    )
    round_col = _pick(ticks, "round_num", "round")
    tick_col = _pick(ticks, "tick")
    steam_col = _pick(ticks, "steamid", "player_steamid")
    if state_col is None or round_col is None or tick_col is None or steam_col is None:
        return {}

    # Earliest sample per (round, steam). For ``round_start_equip_value`` the
    # value is constant across the round, but tracking the earliest tick is a
    # safe pattern regardless of which column we picked from the _pick chain.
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
    "BASE_SCORES",
    "HighlightCandidateDetected",
    "POLARITY",
    "detect_highlights",
]
