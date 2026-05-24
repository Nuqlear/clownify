"""``PlayerStats`` dataclass — every column persisted to ``match_player_stats``.

Defaults are 0/None so partial computations (e.g. only counting stats so
far) still round-trip cleanly. Per-side fields default to ``None`` so the
API can render "—" for "no data" rather than a misleading 0; they get
zero-filled by ``compute_counting_stats`` once rosters are observed.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PlayerStats:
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
    got_knifed: int = 0  # times this player was the victim of a knife kill
    smoke_kills: int = 0
    mvp_rounds: int = 0

    multi_2k: int = 0
    multi_3k: int = 0
    multi_4k: int = 0
    multi_5k: int = 0

    opening_kills: int = 0
    opening_deaths: int = 0

    # ----- per-side counters (T/CT split) --------------------------------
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
    # Blind duration dealt specifically to teammates — the "team-flash" version
    # of flash_duration_delivered_sec (which lumps all victims together).
    teammate_flash_duration_sec: float = 0.0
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
    # If the player survived, uses round_end_tick. Source for Ancient One badge.
    seconds_alive: int = 0
    # Count of weapon-drop events where the picker-up was a teammate. Sugar Daddy badge.
    weapons_dropped_to_teammates: int = 0
    # Count of rounds the player held a defuse kit during live play (max
    # has_defuser over [freeze-end, round-end]). No Kit badge + record.
    defuse_kit_rounds: int = 0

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

        See https://flashed.gg/posts/reverse-engineering-hltv-rating
        rating = 0.0073 * KAST + 0.3591 * KPR - 0.5329 * DPR
               + 0.2372 * Impact + 0.0032 * ADR + 0.1587
        Impact = 2.13 * KPR + 0.42 * APR - 0.41

        The published formula is a linear regression fit to HLTV.org pages,
        so it can extrapolate below zero for tail performances (low kills,
        high deaths). HLTV.org itself clamps the display at 0 — match that.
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
        return max(0.0, round(rating, 3))


def adr(rec: PlayerStats, num_rounds: int) -> float | None:
    """Average damage per round, rounded to 1 decimal."""
    if num_rounds <= 0:
        return None
    return round(rec.damage_dealt / num_rounds, 1)


__all__ = ["PlayerStats", "adr"]
