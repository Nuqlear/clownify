"""Per-player per-match stats.

All match-level stats for one player live on the ``PlayerStats`` dataclass.
Compute functions in this module (and in the sibling per-feature modules)
populate fields by walking the parsed event tables; each function is safe
to call in isolation and idempotent in its writes (it accumulates counts
into the dict, so don't call twice on the same data).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.analysis.parser import ParsedDemo


@dataclass
class PlayerStats:
    """Every field we persist into ``match_player_stats`` for one player.

    Defaults are 0/None so partial computations (e.g. only counting stats so
    far) still round-trip cleanly.
    """

    steam_id: int

    # ----- counting (Phase A) --------------------------------------------
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    damage_dealt: int = 0
    damage_taken: int = 0
    headshot_kills: int = 0
    wallbang_kills: int = 0
    no_scope_kills: int = 0
    knife_kills: int = 0
    smoke_kills: int = 0
    mvp_rounds: int = 0

    multi_2k: int = 0
    multi_3k: int = 0
    multi_4k: int = 0
    multi_5k: int = 0

    opening_kills: int = 0
    opening_deaths: int = 0

    # ----- per-side counters (T/CT split) --------------------------------
    # Attributed per round via the team rosters (rosters carry the halftime
    # flip). Left at None when rosters were unavailable so the API can
    # render "—" for "no data" rather than a misleading 0.
    t_rounds: int | None = None
    ct_rounds: int | None = None
    t_round_wins: int | None = None
    ct_round_wins: int | None = None
    t_kills: int | None = None
    ct_kills: int | None = None
    t_deaths: int | None = None
    ct_deaths: int | None = None
    t_damage_dealt: int | None = None
    ct_damage_dealt: int | None = None
    t_opening_kills: int | None = None
    ct_opening_kills: int | None = None
    t_opening_deaths: int | None = None
    ct_opening_deaths: int | None = None

    # ----- KAST + HLTV rating (Phase B) ----------------------------------
    # Count of rounds in which the player had at least one of: a Kill, an
    # Assist, Survived to round end, or was Traded within 5s of their death.
    kast_rounds: int = 0

    # ----- clutches (Phase B) --------------------------------------------
    clutch_1v1_att: int = 0
    clutch_1v1_won: int = 0
    clutch_1v2_att: int = 0
    clutch_1v2_won: int = 0
    clutch_1v3_att: int = 0
    clutch_1v3_won: int = 0
    clutch_1v4_att: int = 0
    clutch_1v4_won: int = 0
    clutch_1v5_att: int = 0
    clutch_1v5_won: int = 0

    # ----- trades (Phase B) ----------------------------------------------
    trade_kills: int = 0
    trade_deaths: int = 0

    # ----- opening duel attribution (Phase B) ----------------------------
    opening_duel_attempts: int = 0
    opening_duel_wins: int = 0

    # ----- utility (Phase B) ---------------------------------------------
    flashes_thrown: int = 0
    flash_assist_count: int = 0
    flash_duration_delivered_sec: float = 0.0
    enemies_flashed: int = 0
    teammates_flashed: int = 0
    self_flashes: int = 0
    smokes_thrown: int = 0
    molotovs_thrown: int = 0
    molotov_damage: int = 0
    he_thrown: int = 0
    he_damage: int = 0
    util_damage_total: int = 0
    decoys_thrown: int = 0

    # ----- economy (Phase B) ---------------------------------------------
    equipment_value_spent: int = 0
    equipment_value_saved: int = 0
    money_received: int = 0
    money_dropped: int = 0
    saves: int = 0
    kd_pistol_k: int = 0
    kd_pistol_d: int = 0
    kd_eco_k: int = 0
    kd_eco_d: int = 0
    kd_anti_eco_k: int = 0
    kd_anti_eco_d: int = 0
    kd_force_k: int = 0
    kd_force_d: int = 0
    kd_full_k: int = 0
    kd_full_d: int = 0

    # ----- v2 badge signals ---------------------------------------------
    # Sum of (death_tick - round_start_tick) / 64 across rounds in seconds.
    # If the player survived a round, uses round_end_tick instead. Source for
    # the Ancient One badge (high alive-time players).
    seconds_alive: int = 0
    # Count of weapon-drop events where the picker-up was a teammate. Source
    # for the Sugar Daddy badge.
    weapons_dropped_to_teammates: int = 0
    # Count of item_purchase events with item == "item_defuser". Source for
    # the No Kit badge (low purchase rate on CT).
    defuse_kits_purchased: int = 0

    # ----- derived properties --------------------------------------------
    @property
    def kd_ratio(self) -> float | None:
        return round(self.kills / self.deaths, 3) if self.deaths else None

    @property
    def headshot_percent(self) -> float | None:
        return round(100 * self.headshot_kills / self.kills, 2) if self.kills else None

    def kast_percent(self, num_rounds: int) -> float | None:
        if num_rounds <= 0:
            return None
        return round(100 * self.kast_rounds / num_rounds, 2)

    def trade_percent(self) -> float | None:
        """Percent of OWN deaths that were traded within 5s."""
        if self.deaths <= 0:
            return None
        return round(100 * self.trade_deaths / self.deaths, 2)

    def opening_duel_win_percent(self) -> float | None:
        if self.opening_duel_attempts <= 0:
            return None
        return round(100 * self.opening_duel_wins / self.opening_duel_attempts, 2)

    def hltv_rating(self, num_rounds: int) -> float | None:
        """HLTV 2.1 rating formula.

        Public formula: see https://flashed.gg/posts/reverse-engineering-hltv-rating
        rating = 0.0073 * KAST + 0.3591 * KPR
               − 0.5329 * DPR + 0.2372 * Impact
               + 0.0032 * ADR + 0.1587
        Where Impact = 2.13 * KPR + 0.42 * APR − 0.41
        """
        if num_rounds <= 0:
            return None
        kpr = self.kills / num_rounds
        dpr = self.deaths / num_rounds
        apr = self.assists / num_rounds
        impact = 2.13 * kpr + 0.42 * apr - 0.41
        kast_pct = self.kast_percent(num_rounds) or 0.0
        adr_val = self.damage_dealt / num_rounds
        rating = (
            0.0073 * kast_pct
            + 0.3591 * kpr
            - 0.5329 * dpr
            + 0.2372 * impact
            + 0.0032 * adr_val
            + 0.1587
        )
        return round(rating, 3)


def compute_counting_stats(
    parsed: ParsedDemo,
    *,
    num_rounds: int,
    mvp_steam_ids_per_round: Mapping[int, int | None],
    opening_killer_per_round: Mapping[int, int | None],
    opening_victim_per_round: Mapping[int, int | None],
    rosters: Mapping[int, Mapping[int, str]] | None = None,
    round_winner_sides: Mapping[int, str | None] | None = None,
) -> dict[int, PlayerStats]:
    """Phase-A pass: K/D/A, ADR contributors, multi-kills, openings, MVP, specialty kills.

    When ``rosters`` (per-round ``{round: {steam_id: "T"|"CT"}}``) and
    ``round_winner_sides`` are provided, the per-side counters on
    :class:`PlayerStats` are populated. Both are optional so legacy callers
    keep working — the per-side fields stay at ``None`` in that case.
    """
    stats: dict[int, PlayerStats] = {}

    def s(sid: int) -> PlayerStats:
        if sid not in stats:
            stats[sid] = PlayerStats(steam_id=sid)
        return stats[sid]

    _count_kills_and_specialties(parsed, s, rosters)
    _count_damages(parsed, s, rosters)
    _count_multi_kills(parsed, stats)
    _count_mvp(mvp_steam_ids_per_round, s)
    _count_openings(opening_killer_per_round, opening_victim_per_round, s, rosters)
    if rosters is not None and round_winner_sides is not None:
        _count_per_side_rounds(rosters, round_winner_sides, s)
    # Once we've attempted per-side attribution, zero-fill any side counter
    # that never fired so the persisted row carries 0 (not NULL) for "I was
    # on this side and did nothing." NULL is reserved for "this match was
    # parsed before per-side tracking existed."
    if rosters is not None:
        for rec in stats.values():
            _finalize_side_fields(rec)
    return stats


def adr(rec: PlayerStats, num_rounds: int) -> float | None:
    """Average damage per round, rounded to 1 decimal."""
    if num_rounds <= 0:
        return None
    return round(rec.damage_dealt / num_rounds, 1)


# ---------------------------------------------------------------- internals


def _count_kills_and_specialties(
    parsed: ParsedDemo,
    get: Any,
    rosters: Mapping[int, Mapping[int, str]] | None,
) -> None:
    if parsed.kills is None:
        return
    for row in parsed.kills.iter_rows(named=True):
        attacker = _to_int(row.get("attacker_steamid"))
        victim = _to_int(row.get("victim_steamid"))
        assister = _to_int(row.get("assister_steamid"))
        round_num = _to_int(row.get("round_num"))

        if victim is not None:
            get(victim).deaths += 1
            if rosters is not None:
                victim_side = _side_for(rosters, round_num, victim)
                if victim_side == "T":
                    _bump_side(get(victim), "t_deaths")
                elif victim_side == "CT":
                    _bump_side(get(victim), "ct_deaths")
        if assister is not None and assister != attacker:
            get(assister).assists += 1
        if attacker is None or attacker == victim:
            continue

        rec = get(attacker)
        rec.kills += 1
        if rosters is not None:
            attacker_side = _side_for(rosters, round_num, attacker)
            if attacker_side == "T":
                _bump_side(rec, "t_kills")
            elif attacker_side == "CT":
                _bump_side(rec, "ct_kills")
        if row.get("headshot"):
            rec.headshot_kills += 1
        if _truthy(row, "penetrated", "is_wallbang"):
            rec.wallbang_kills += 1
        if _truthy(row, "noscope", "is_no_scope"):
            rec.no_scope_kills += 1
        if _truthy(row, "thrusmoke", "through_smoke"):
            rec.smoke_kills += 1
        if _is_knife(row.get("weapon")):
            rec.knife_kills += 1


def _count_damages(
    parsed: ParsedDemo,
    get: Any,
    rosters: Mapping[int, Mapping[int, str]] | None,
) -> None:
    if parsed.damages is None:
        return
    dmg_col = _pick_dmg_col(parsed.damages)
    if dmg_col is None:
        return
    for row in parsed.damages.iter_rows(named=True):
        amount = int(row.get(dmg_col) or 0)
        if amount <= 0:
            continue
        attacker = _to_int(row.get("attacker_steamid"))
        victim = _to_int(row.get("victim_steamid"))
        round_num = _to_int(row.get("round_num"))
        if attacker is not None and attacker != victim:
            rec = get(attacker)
            rec.damage_dealt += amount
            if rosters is not None:
                attacker_side = _side_for(rosters, round_num, attacker)
                if attacker_side == "T":
                    _bump_side(rec, "t_damage_dealt", amount)
                elif attacker_side == "CT":
                    _bump_side(rec, "ct_damage_dealt", amount)
        if victim is not None:
            get(victim).damage_taken += amount


def _count_multi_kills(parsed: ParsedDemo, stats: dict[int, PlayerStats]) -> None:
    if parsed.kills is None:
        return
    per_round_kills: dict[int, Counter[int]] = defaultdict(Counter)
    for row in parsed.kills.iter_rows(named=True):
        round_num = _to_int(row.get("round_num"))
        attacker = _to_int(row.get("attacker_steamid"))
        victim = _to_int(row.get("victim_steamid"))
        if round_num is None or attacker is None or attacker == victim:
            continue
        per_round_kills[round_num][attacker] += 1

    for killer_counts in per_round_kills.values():
        for steam_id, count in killer_counts.items():
            if steam_id not in stats:
                stats[steam_id] = PlayerStats(steam_id=steam_id)
            rec = stats[steam_id]
            if count == 2:
                rec.multi_2k += 1
            elif count == 3:
                rec.multi_3k += 1
            elif count == 4:
                rec.multi_4k += 1
            elif count >= 5:
                rec.multi_5k += 1


def _count_mvp(mvp_per_round: Mapping[int, int | None], get: Any) -> None:
    for steam_id in mvp_per_round.values():
        if steam_id is None:
            continue
        get(steam_id).mvp_rounds += 1


def _count_openings(
    opening_killer: Mapping[int, int | None],
    opening_victim: Mapping[int, int | None],
    get: Any,
    rosters: Mapping[int, Mapping[int, str]] | None,
) -> None:
    """Attribute opening-round events.

    ``opening_kills`` and ``opening_deaths`` count rounds where the player
    landed/took the first kill. ``opening_duel_attempts`` and
    ``opening_duel_wins`` describe the duel itself: every round in which the
    player was involved in the opening engagement is an attempt; wins are
    the rounds they took the kill rather than the death.
    """
    for round_num, killer in opening_killer.items():
        if killer is None:
            continue
        rec = get(killer)
        rec.opening_kills += 1
        rec.opening_duel_attempts += 1
        rec.opening_duel_wins += 1
        if rosters is not None:
            side = _side_for(rosters, round_num, killer)
            if side == "T":
                _bump_side(rec, "t_opening_kills")
            elif side == "CT":
                _bump_side(rec, "ct_opening_kills")
    for round_num, victim in opening_victim.items():
        if victim is None:
            continue
        rec = get(victim)
        rec.opening_deaths += 1
        rec.opening_duel_attempts += 1
        if rosters is not None:
            side = _side_for(rosters, round_num, victim)
            if side == "T":
                _bump_side(rec, "t_opening_deaths")
            elif side == "CT":
                _bump_side(rec, "ct_opening_deaths")


def _count_per_side_rounds(
    rosters: Mapping[int, Mapping[int, str]],
    winner_sides: Mapping[int, str | None],
    get: Any,
) -> None:
    """Count rounds played + rounds won per side per player.

    A player is "in" a round if they appear in that round's roster (which is
    built from the union of kill/damage events, so it proxies for being
    actively in play that round).
    """
    for round_num, roster in rosters.items():
        winner = winner_sides.get(round_num)
        for steam_id, side in roster.items():
            rec = get(steam_id)
            if side == "T":
                _bump_side(rec, "t_rounds")
                if winner == "T":
                    _bump_side(rec, "t_round_wins")
                elif winner is not None:
                    _bump_side(rec, "t_round_wins", 0)
            elif side == "CT":
                _bump_side(rec, "ct_rounds")
                if winner == "CT":
                    _bump_side(rec, "ct_round_wins")
                elif winner is not None:
                    _bump_side(rec, "ct_round_wins", 0)


def _side_for(
    rosters: Mapping[int, Mapping[int, str]],
    round_num: int | None,
    steam_id: int,
) -> str | None:
    if round_num is None:
        return None
    return rosters.get(round_num, {}).get(steam_id)


def _bump_side(rec: PlayerStats, attr: str, amount: int = 1) -> None:
    """Increment a per-side counter, initialising from ``None`` to 0 on first hit."""
    current = getattr(rec, attr)
    setattr(rec, attr, (current or 0) + amount)


_PER_SIDE_FIELDS = (
    "t_rounds",
    "ct_rounds",
    "t_round_wins",
    "ct_round_wins",
    "t_kills",
    "ct_kills",
    "t_deaths",
    "ct_deaths",
    "t_damage_dealt",
    "ct_damage_dealt",
    "t_opening_kills",
    "ct_opening_kills",
    "t_opening_deaths",
    "ct_opening_deaths",
)


def _finalize_side_fields(rec: PlayerStats) -> None:
    for attr in _PER_SIDE_FIELDS:
        if getattr(rec, attr) is None:
            setattr(rec, attr, 0)


def _truthy(row: dict[str, Any], *names: str) -> bool:
    for n in names:
        v = row.get(n)
        if v is True or v == 1:
            return True
    return False


def _is_knife(weapon: Any) -> bool:
    if not isinstance(weapon, str):
        return False
    w = weapon.lower()
    return "knife" in w or w == "bayonet"


def _pick_dmg_col(df: Any) -> str | None:
    # Prefer HP-clamped damage so ADR / damage_dealt match HLTV / scoreboard
    # (raw `dmg_health` overshoots by 4×+ on AWP headshots). See persistence
    # `_insert_damages` for the full explanation.
    for name in ("dmg_health_real", "dmg_health", "damage", "hp_damage"):
        if name in df.columns:
            return name
    return None


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


__all__ = ["PlayerStats", "compute_counting_stats", "adr"]
