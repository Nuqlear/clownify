"""Utility (grenade) metrics: throws, flash effects, util damage.

We read three sources:

  * ``parsed.grenades`` — one row per thrown grenade; classify by type.
  * ``parsed.flashes`` — per-flash detonation events with affected players
    and blind durations (used for flash assist + enemy/teammate breakdown).
  * ``parsed.damages`` — sum HE / molotov damage from `weapon` column.

Flash effect attribution needs team rosters so we can split "enemies
flashed" vs "teammates flashed". If side info isn't available we credit
the count to ``enemies_flashed`` as the default since most flashes hit
enemies in normal play.
"""

from __future__ import annotations


from app.analysis.core.coerce import to_float, to_int
from app.analysis.core.pick import pick_dmg_col
from app.analysis.core.side import Side
from app.analysis.parsing.parsed_demo import ParsedDemo
from app.analysis.stats.player_stats import PlayerStats
from app.analysis.stats.base import ComputeContext, StatComputer
from app.analysis.stats.base import get_or_create


def compute_utility(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    *,
    rosters: dict[int, dict[int, Side]],
) -> None:
    _count_throws(parsed, stats)
    _count_util_damage(parsed, stats)
    _count_flash_effects(parsed, stats, rosters)
    _count_flash_assists(parsed, stats)


def _count_throws(parsed: ParsedDemo, stats: dict[int, PlayerStats]) -> None:
    """Tally grenades thrown per player.

    Primary source is demoparser2's ``weapon_fire`` (one event per throw,
    keyed by the stable ``user_steamid``). awpy's ``grenades`` / ``shots``
    tables drop or mis-attribute throws for players who reconnect mid-match
    — same class of bug as ``Demo.flashes`` returning empty — which produced
    impossible lines like "2 thrown, 16 enemies flashed". We fall back to the
    grenades table only when ``weapon_fire`` is unavailable (parse failure).
    """
    if parsed.weapon_fire is not None:
        for row in parsed.weapon_fire.iter_rows(named=True):
            thrower = to_int(row.get("user_steamid") or row.get("player_steamid"))
            if thrower is None:
                continue
            _classify_throw(get_or_create(stats, thrower), (row.get("weapon") or "").lower())
    elif parsed.grenades is not None:
        for row in parsed.grenades.iter_rows(named=True):
            thrower = to_int(row.get("thrower_steamid"))
            if thrower is None:
                continue
            _classify_throw(get_or_create(stats, thrower), (row.get("grenade_type") or "").lower())


def _classify_throw(rec: PlayerStats, token: str) -> None:
    """Increment the right throw counter from a weapon/grenade-type token.

    Handles both ``weapon_fire`` weapon names (``weapon_flashbang``) and
    normalised grenade-type slugs (``flashbang``); non-grenade weapons
    (guns, knives) match nothing and are silently ignored.
    """
    if "smoke" in token:
        rec.smokes_thrown += 1
    elif "molotov" in token or "incendiary" in token or "incgrenade" in token:
        rec.molotovs_thrown += 1
    elif "flash" in token:
        rec.flashes_thrown += 1
    elif "hegrenade" in token or token == "he":
        rec.he_thrown += 1
    elif "decoy" in token:
        rec.decoys_thrown += 1


def _count_util_damage(parsed: ParsedDemo, stats: dict[int, PlayerStats]) -> None:
    if parsed.damages is None:
        return
    if "weapon" not in parsed.damages.columns:
        return
    dmg_col = pick_dmg_col(parsed.damages)
    if dmg_col is None:
        return
    for row in parsed.damages.iter_rows(named=True):
        attacker = to_int(row.get("attacker_steamid"))
        victim = to_int(row.get("victim_steamid"))
        if attacker is None or attacker == victim:
            continue
        weapon = (row.get("weapon") or "").lower()
        amount = int(row.get(dmg_col) or 0)
        if amount <= 0:
            continue
        rec = get_or_create(stats, attacker)
        if "hegrenade" in weapon or weapon == "he":
            rec.he_damage += amount
            rec.util_damage_total += amount
        elif "molotov" in weapon or "incendiary" in weapon or "inferno" in weapon:
            rec.molotov_damage += amount
            rec.util_damage_total += amount


def _count_flash_effects(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    rosters: dict[int, dict[int, Side]],
) -> None:
    if parsed.flashes is None:
        return
    for row in parsed.flashes.iter_rows(named=True):
        thrower = to_int(row.get("attacker_steamid") or row.get("thrower_steamid"))
        victim = to_int(row.get("flashed_steamid") or row.get("victim_steamid"))
        round_num = to_int(row.get("round_num")) or 0
        duration = to_float(row.get("blind_duration") or row.get("duration"))
        if thrower is None or victim is None:
            continue
        rec = get_or_create(stats, thrower)
        if duration:
            rec.flash_duration_delivered_sec += duration

        if thrower == victim:
            rec.self_flashes += 1
            continue

        roster = rosters.get(round_num, {})
        thrower_side = roster.get(thrower)
        victim_side = roster.get(victim)
        if thrower_side and victim_side and thrower_side == victim_side:
            rec.teammates_flashed += 1
            if duration:
                rec.teammate_flash_duration_sec += duration
        else:
            rec.enemies_flashed += 1


def _count_flash_assists(parsed: ParsedDemo, stats: dict[int, PlayerStats]) -> None:
    """awpy puts the flash-assist credit on the kill row via two columns:

      * ``assistedflash``: True iff the assist on this kill was from a flash
      * ``assister_steamid``: who got the assist credit

    When both apply we credit ``flash_assist_count`` to the assister.
    """
    if parsed.kills is None:
        return
    has_flag = "assistedflash" in parsed.kills.columns
    has_assister = "assister_steamid" in parsed.kills.columns
    if not (has_flag and has_assister):
        return
    for row in parsed.kills.iter_rows(named=True):
        if not row.get("assistedflash"):
            continue
        flasher = to_int(row.get("assister_steamid"))
        attacker = to_int(row.get("attacker_steamid"))
        if flasher is None or flasher == attacker:
            continue
        get_or_create(stats, flasher).flash_assist_count += 1


__all__ = ["UtilityComputer", "compute_utility"]


class UtilityComputer(StatComputer):
    name = "utility"

    def compute(self, ctx: ComputeContext) -> None:
        compute_utility(ctx.parsed, ctx.stats.as_dict(), rosters=ctx.rosters)
