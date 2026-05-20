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

from typing import Any

from app.analysis.parser import ParsedDemo
from app.analysis.stats import PlayerStats


def compute_utility(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    *,
    rosters: dict[int, dict[int, str]],
) -> None:
    _count_throws(parsed, stats)
    _count_util_damage(parsed, stats)
    _count_flash_effects(parsed, stats, rosters)
    _count_flash_assists(parsed, stats)


def _count_throws(parsed: ParsedDemo, stats: dict[int, PlayerStats]) -> None:
    if parsed.grenades is None:
        return
    for row in parsed.grenades.iter_rows(named=True):
        thrower = _int(row.get("thrower_steamid"))
        if thrower is None:
            continue
        gtype = (row.get("grenade_type") or "").lower()
        rec = _ensure(stats, thrower)
        if "smoke" in gtype:
            rec.smokes_thrown += 1
        elif "molotov" in gtype or "incendiary" in gtype:
            rec.molotovs_thrown += 1
        elif "flash" in gtype:
            rec.flashes_thrown += 1
        elif "he_grenade" in gtype or gtype == "he" or "hegrenade" in gtype:
            rec.he_thrown += 1
        elif "decoy" in gtype:
            rec.decoys_thrown += 1


def _count_util_damage(parsed: ParsedDemo, stats: dict[int, PlayerStats]) -> None:
    if parsed.damages is None:
        return
    if "weapon" not in parsed.damages.columns:
        return
    dmg_col = _pick_dmg_col(parsed.damages)
    if dmg_col is None:
        return
    for row in parsed.damages.iter_rows(named=True):
        attacker = _int(row.get("attacker_steamid"))
        victim = _int(row.get("victim_steamid"))
        if attacker is None or attacker == victim:
            continue
        weapon = (row.get("weapon") or "").lower()
        amount = int(row.get(dmg_col) or 0)
        if amount <= 0:
            continue
        rec = _ensure(stats, attacker)
        if "hegrenade" in weapon or weapon == "he":
            rec.he_damage += amount
            rec.util_damage_total += amount
        elif "molotov" in weapon or "incendiary" in weapon or "inferno" in weapon:
            rec.molotov_damage += amount
            rec.util_damage_total += amount


def _count_flash_effects(
    parsed: ParsedDemo,
    stats: dict[int, PlayerStats],
    rosters: dict[int, dict[int, str]],
) -> None:
    if parsed.flashes is None:
        return
    for row in parsed.flashes.iter_rows(named=True):
        thrower = _int(row.get("attacker_steamid") or row.get("thrower_steamid"))
        victim = _int(row.get("flashed_steamid") or row.get("victim_steamid"))
        round_num = _int(row.get("round_num")) or 0
        duration = _float(row.get("blind_duration") or row.get("duration"))
        if thrower is None or victim is None:
            continue
        rec = _ensure(stats, thrower)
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
        flasher = _int(row.get("assister_steamid"))
        attacker = _int(row.get("attacker_steamid"))
        if flasher is None or flasher == attacker:
            continue
        _ensure(stats, flasher).flash_assist_count += 1


def _ensure(stats: dict[int, PlayerStats], steam_id: int) -> PlayerStats:
    if steam_id not in stats:
        stats[steam_id] = PlayerStats(steam_id=steam_id)
    return stats[steam_id]


def _pick_dmg_col(df: Any) -> str | None:
    # Prefer HP-clamped damage (`dmg_health_real`); see persistence for why.
    for name in ("dmg_health_real", "dmg_health", "damage", "hp_damage"):
        if name in df.columns:
            return name
    return None


def _int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


__all__ = ["compute_utility"]
