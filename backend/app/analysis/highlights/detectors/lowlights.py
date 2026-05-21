"""Lowlight detectors — moments where the friend was on the wrong side
of the play. Includes team-frag / self-frag / team-harm / inverse-of-
knife-kill flavors and the "0 damage all round" + "whiffed AWP" misses.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.analysis.highlights.detectors.base import (
    Detector,
    DetectionContext,
    HighlightCandidateDetected,
)
from app.analysis.highlights.types import HighlightType
from app.analysis.core.weapons import (
    WeaponKind,
    classify_weapon,
    is_fire_grenade,
    is_knife,
    is_pistol,
    is_world,
)

# Lowlight thresholds.
SELF_FLASH_MIN_DURATION_S = 2.0
SELF_FLASH_DEATH_WINDOW_TICKS = 192  # 3s @ 64 tickrate
TEAM_FLASH_LONG_MIN_DURATION_S = 3.0
TEAM_DAMAGE_HIGH_THRESHOLD = 80
ZERO_DAMAGE_MIN_ALIVE_TICKS = 45 * 64  # 45 seconds alive in the round
WHIFFED_AWP_MIN_SHOTS = 3
ECO_VICTIM_ATTACKER_EQUIP_CEILING = 1500
ECO_VICTIM_VICTIM_EQUIP_FLOOR = 3500


class TeamKillDetector(Detector):
    """Friend killed a teammate (friendly fire — reduced in Premier but
    possible)."""

    key = HighlightType.TEAM_KILL

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for k in ctx.iter_kills():
            if k.attacker is None or k.victim is None or k.attacker == k.victim:
                continue
            if not ctx.is_friend(k.attacker):
                continue
            if not ctx.are_teammates(k.round_num, k.attacker, k.victim):
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.TEAM_KILL,
                    player_steam_id=k.attacker,
                    round_number=k.round_num,
                    tick_start=k.tick,
                    tick_end=k.tick,
                    description=f"Team kill, round {k.round_num}",
                )
            )
        return out


class SelfKillDetector(Detector):
    """Self-frags split into self_kill_grenade (own nade) and
    self_kill_fall (world).

    Both share the same trigger shape — ``attacker_steamid ==
    victim_steamid`` or no attacker — but emit different types so the UI
    can render the bounce-back nade case differently from the
    fell-off-the-map case.
    """

    key = HighlightType.SELF_KILL_GRENADE

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for k in ctx.iter_kills():
            if k.victim is None or k.victim not in ctx.friends:
                continue
            kind = classify_weapon(k.weapon)

            type_: HighlightType | None = None
            # Self-kill: attacker == victim and the killing weapon is a grenade.
            if k.attacker == k.victim and kind in (
                WeaponKind.GRENADE_HE,
                WeaponKind.GRENADE_FIRE,
                WeaponKind.GRENADE_FLASH,
                WeaponKind.GRENADE_SMOKE,
                WeaponKind.GRENADE_DECOY,
            ):
                type_ = HighlightType.SELF_KILL_GRENADE
            # World / fall damage: weapon must look world-y AND either no
            # attacker (some fall deaths) or attacker is self. Without the
            # weapon guard, bomb explosions (attacker=None,
            # weapon="planted_c4") get misclassified as self-frags.
            elif is_world(k.weapon) and (k.attacker is None or k.attacker == k.victim):
                type_ = HighlightType.SELF_KILL_FALL

            if type_ is None:
                continue
            out.append(
                ctx.make_candidate(
                    type=type_,
                    player_steam_id=k.victim,
                    round_number=k.round_num,
                    tick_start=k.tick,
                    tick_end=k.tick,
                    description=f"{type_.value.replace('_', ' ').title()}, round {k.round_num}",
                )
            )
        return out


class SelfFlashThenDiedDetector(Detector):
    """Friend self-flashed for ≥ 2s, then died to an opponent within 3s.

    Plain self-flashes (no death) are NOT emitted — pros use them for
    intentional popflashes. Only the death-while-blind variant is funny.
    """

    key = HighlightType.SELF_FLASH_THEN_DIED

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        # Build (friend → list of (tick, round_num)) for self-flashes.
        self_flashes: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for f in ctx.iter_flashes():
            if f.attacker is None or f.victim is None or f.attacker != f.victim:
                continue
            if not ctx.is_friend(f.attacker):
                continue
            if f.duration is None or f.duration < SELF_FLASH_MIN_DURATION_S:
                continue
            self_flashes[f.attacker].append((f.tick, f.round_num))

        if not self_flashes:
            return []

        deaths_by_victim: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for k in ctx.iter_kills():
            if k.victim is None:
                continue
            deaths_by_victim[k.victim].append(
                {"tick": k.tick, "attacker": k.attacker, "round_num": k.round_num}
            )

        out: list[HighlightCandidateDetected] = []
        emitted: set[tuple[int, int]] = set()  # (friend, round_num) — one per round
        for friend, flashes in self_flashes.items():
            for flash_tick, round_num in flashes:
                if (friend, round_num) in emitted:
                    continue
                for death in deaths_by_victim.get(friend, []):
                    if death["round_num"] != round_num:
                        continue
                    death_tick = int(death["tick"])
                    if not (flash_tick <= death_tick <= flash_tick + SELF_FLASH_DEATH_WINDOW_TICKS):
                        continue
                    killer = death["attacker"]
                    if killer is None or killer == friend:
                        continue
                    if ctx.are_teammates(round_num, killer, friend):
                        continue  # teammate kill — handled elsewhere
                    out.append(
                        ctx.make_candidate(
                            type=HighlightType.SELF_FLASH_THEN_DIED,
                            player_steam_id=friend,
                            round_number=round_num,
                            tick_start=flash_tick,
                            tick_end=death_tick,
                            description=f"Self-flashed, died blind, round {round_num}",
                        )
                    )
                    emitted.add((friend, round_num))
                    break
        return out


class TeamFlashLongDetector(Detector):
    """Friend flashed a teammate for ≥ 3s. Skip self-flashes."""

    key = HighlightType.TEAM_FLASH_LONG

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for f in ctx.iter_flashes():
            if f.attacker is None or f.victim is None or f.attacker == f.victim:
                continue
            if not ctx.is_friend(f.attacker):
                continue
            if f.duration is None or f.duration < TEAM_FLASH_LONG_MIN_DURATION_S:
                continue
            if not ctx.are_teammates(f.round_num, f.attacker, f.victim):
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.TEAM_FLASH_LONG,
                    player_steam_id=f.attacker,
                    round_number=f.round_num,
                    tick_start=f.tick,
                    tick_end=f.tick,
                    description=f"Long team flash ({f.duration:.1f}s), round {f.round_num}",
                )
            )
        return out


class TeamDamageHighDetector(Detector):
    """Friend dealt ≥ 80 HP damage to teammates in a single round (no
    team-kill).

    If the friend's team damage led to a team-kill, ``TeamKillDetector``
    already covers it; this detector adds the case where damage is heavy
    but nobody died from it.
    """

    key = HighlightType.TEAM_DAMAGE_HIGH

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        # First pass: identify (round, friend) pairs that already produced
        # a team-kill so we don't double-count.
        team_kill_keys: set[tuple[int, int]] = set()
        for k in ctx.iter_kills():
            if k.attacker is None or k.victim is None or k.attacker == k.victim:
                continue
            if not ctx.is_friend(k.attacker):
                continue
            if ctx.are_teammates(k.round_num, k.attacker, k.victim):
                team_kill_keys.add((k.round_num, k.attacker))

        totals: dict[tuple[int, int], int] = defaultdict(int)
        first_tick: dict[tuple[int, int], int] = {}
        last_tick: dict[tuple[int, int], int] = {}
        for d in ctx.iter_damages():
            if d.attacker is None or d.victim is None or d.attacker == d.victim:
                continue
            if not ctx.is_friend(d.attacker):
                continue
            if not ctx.are_teammates(d.round_num, d.attacker, d.victim):
                continue
            if d.amount <= 0:
                continue
            key = (d.round_num, d.attacker)
            totals[key] += d.amount
            first_tick.setdefault(key, d.tick)
            last_tick[key] = d.tick

        out: list[HighlightCandidateDetected] = []
        for (round_num, friend), total in totals.items():
            if total < TEAM_DAMAGE_HIGH_THRESHOLD:
                continue
            if (round_num, friend) in team_kill_keys:
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.TEAM_DAMAGE_HIGH,
                    player_steam_id=friend,
                    round_number=round_num,
                    tick_start=first_tick[(round_num, friend)],
                    tick_end=last_tick[(round_num, friend)],
                    description=f"{total} team damage, round {round_num}",
                )
            )
        return out


class GotKnifedDetector(Detector):
    """Friend was knifed by an opponent (inverse of knife_kill)."""

    key = HighlightType.GOT_KNIFED

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for k in ctx.iter_kills():
            if k.victim is None or k.victim not in ctx.friends:
                continue
            if k.attacker is None or k.attacker == k.victim:
                continue
            if not is_knife(k.weapon):
                continue
            # Must be an opponent — friendly-fire knife kills are
            # already logged as ``team_kill``.
            if ctx.are_teammates(k.round_num, k.attacker, k.victim):
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.GOT_KNIFED,
                    player_steam_id=k.victim,
                    round_number=k.round_num,
                    tick_start=k.tick,
                    tick_end=k.tick,
                    description=f"Got knifed, round {k.round_num}",
                )
            )
        return out


class GotBurnedToDeathDetector(Detector):
    """Friend died to an enemy fire grenade (molotov / inferno /
    incgrenade).

    Friendly-fire molly is ``team_kill``, not this. Self-frags are
    handled by ``self_kill_grenade``.
    """

    key = HighlightType.GOT_BURNED_TO_DEATH

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for k in ctx.iter_kills():
            if k.victim is None or k.victim not in ctx.friends:
                continue
            if k.attacker is None or k.attacker == k.victim:
                continue
            if not is_fire_grenade(k.weapon):
                continue
            if ctx.are_teammates(k.round_num, k.attacker, k.victim):
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.GOT_BURNED_TO_DEATH,
                    player_steam_id=k.victim,
                    round_number=k.round_num,
                    tick_start=k.tick,
                    tick_end=k.tick,
                    description=f"Burned to death, round {k.round_num}",
                )
            )
        return out


class NadeInHandAtDeathDetector(Detector):
    """Friend killed by an enemy while holding an unthrown grenade.

    Requires per-tick ``active_weapon`` in the ticks DataFrame. The
    current parser doesn't extract this — the detector short-circuits
    until ``active_weapon`` lands in ``EXTRA_PLAYER_PROPS``.
    """

    key = HighlightType.NADE_IN_HAND_AT_DEATH

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        if ctx.parsed.ticks is None or ctx.parsed.kills is None:
            return []
        cols = ctx.parsed.ticks.columns
        if not any(c in cols for c in ("active_weapon", "active_weapon_name", "weapon")):
            return []
        # If we ever wire this on, it would need: friend at death tick has
        # active_weapon in GRENADE_SLUGS, and no grenades_df row exists
        # for friend in the round. Until then we short-circuit.
        return []


class ZeroDamageRoundDetector(Detector):
    """Friend alive ≥ 45s of the round, did 0 damage.

    Tick-window proxy for "alive ≥ 45s": the round's start tick is the
    minimum kill tick in the round (close enough); the friend's death
    tick is taken from the kills DataFrame (or treated as alive at round
    end if they never appear as victim).
    """

    key = HighlightType.ZERO_DAMAGE_ROUND

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        round_first_tick: dict[int, int] = {}
        round_last_tick: dict[int, int] = {}
        deaths: dict[tuple[int, int], int] = {}  # (round, friend) → death tick
        for k in ctx.iter_kills():
            if k.round_num not in round_first_tick or k.tick < round_first_tick[k.round_num]:
                round_first_tick[k.round_num] = k.tick
            if k.round_num not in round_last_tick or k.tick > round_last_tick[k.round_num]:
                round_last_tick[k.round_num] = k.tick
            if k.victim is not None and k.victim in ctx.friends:
                key = (k.round_num, k.victim)
                if key not in deaths or k.tick < deaths[key]:
                    deaths[key] = k.tick

        damage_dealt: dict[tuple[int, int], int] = defaultdict(int)
        for d in ctx.iter_damages():
            if d.attacker is None or d.attacker == d.victim:
                continue
            if not ctx.is_friend(d.attacker):
                continue
            damage_dealt[(d.round_num, d.attacker)] += d.amount

        out: list[HighlightCandidateDetected] = []
        for r in ctx.rounds:
            roster = ctx.rosters.get(r.round_number, {})
            round_start = round_first_tick.get(r.round_number)
            round_end = round_last_tick.get(r.round_number)
            if round_start is None or round_end is None:
                continue
            for friend in ctx.friends:
                if friend not in roster:
                    continue
                if damage_dealt.get((r.round_number, friend), 0) > 0:
                    continue
                death_tick = deaths.get((r.round_number, friend))
                if death_tick is None:
                    alive_ticks = round_end - round_start
                else:
                    alive_ticks = death_tick - round_start
                if alive_ticks < ZERO_DAMAGE_MIN_ALIVE_TICKS:
                    continue
                tick_end = death_tick if death_tick is not None else round_end
                out.append(
                    ctx.make_candidate(
                        type=HighlightType.ZERO_DAMAGE_ROUND,
                        player_steam_id=friend,
                        round_number=r.round_number,
                        tick_start=round_start,
                        tick_end=tick_end,
                        description=f"0 damage in {alive_ticks // 64}s, round {r.round_number}",
                    )
                )
        return out


class WhiffedAwpDetector(Detector):
    """Friend fired ≥ 3 AWP shots in a round and landed 0 hits with the
    AWP."""

    key = HighlightType.WHIFFED_AWP

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        awp_shots: dict[tuple[int, int], list[int]] = defaultdict(list)
        for s in ctx.iter_shots():
            if not ctx.is_friend(s.player):
                continue
            if classify_weapon(s.weapon) is not WeaponKind.AWP:
                continue
            assert s.player is not None
            awp_shots[(s.round_num, s.player)].append(s.tick)

        if not awp_shots:
            return []

        awp_hits: set[tuple[int, int]] = set()
        for d in ctx.iter_damages():
            if not ctx.is_friend(d.attacker):
                continue
            if classify_weapon(d.weapon) is not WeaponKind.AWP:
                continue
            assert d.attacker is not None
            awp_hits.add((d.round_num, d.attacker))

        out: list[HighlightCandidateDetected] = []
        for (round_num, friend), ticks in awp_shots.items():
            if len(ticks) < WHIFFED_AWP_MIN_SHOTS:
                continue
            if (round_num, friend) in awp_hits:
                continue
            ticks.sort()
            out.append(
                ctx.make_candidate(
                    type=HighlightType.WHIFFED_AWP,
                    player_steam_id=friend,
                    round_number=round_num,
                    tick_start=ticks[0],
                    tick_end=ticks[-1],
                    description=f"Whiffed {len(ticks)} AWP shots, round {round_num}",
                )
            )
        return out


class EcoVictimDetector(Detector):
    """Friend (full buy) killed by an attacker on eco using a pistol.

    Captures the "I had AK + armor + util and got dome'd by a guy with a
    Glock" moment.
    """

    key = HighlightType.ECO_VICTIM

    def detect(self, ctx: DetectionContext) -> list[HighlightCandidateDetected]:
        out: list[HighlightCandidateDetected] = []
        for k in ctx.iter_kills():
            if k.victim is None or k.victim not in ctx.friends:
                continue
            if k.attacker is None or k.attacker == k.victim:
                continue
            if not is_pistol(k.weapon):
                continue
            if ctx.are_teammates(k.round_num, k.attacker, k.victim):
                continue  # team-kill, handled elsewhere
            victim_equip = ctx.round_start_equip.get((k.round_num, k.victim))
            attacker_equip = ctx.round_start_equip.get((k.round_num, k.attacker))
            if victim_equip is None or attacker_equip is None:
                continue
            if victim_equip < ECO_VICTIM_VICTIM_EQUIP_FLOOR:
                continue
            if attacker_equip >= ECO_VICTIM_ATTACKER_EQUIP_CEILING:
                continue
            out.append(
                ctx.make_candidate(
                    type=HighlightType.ECO_VICTIM,
                    player_steam_id=k.victim,
                    round_number=k.round_num,
                    tick_start=k.tick,
                    tick_end=k.tick,
                    description=f"Eco-fragged with pistol, round {k.round_num}",
                )
            )
        return out


__all__ = [
    "ECO_VICTIM_ATTACKER_EQUIP_CEILING",
    "ECO_VICTIM_VICTIM_EQUIP_FLOOR",
    "EcoVictimDetector",
    "GotBurnedToDeathDetector",
    "GotKnifedDetector",
    "NadeInHandAtDeathDetector",
    "SELF_FLASH_DEATH_WINDOW_TICKS",
    "SELF_FLASH_MIN_DURATION_S",
    "SelfFlashThenDiedDetector",
    "SelfKillDetector",
    "TEAM_DAMAGE_HIGH_THRESHOLD",
    "TEAM_FLASH_LONG_MIN_DURATION_S",
    "TeamDamageHighDetector",
    "TeamFlashLongDetector",
    "TeamKillDetector",
    "WHIFFED_AWP_MIN_SHOTS",
    "WhiffedAwpDetector",
    "ZERO_DAMAGE_MIN_ALIVE_TICKS",
    "ZeroDamageRoundDetector",
]
