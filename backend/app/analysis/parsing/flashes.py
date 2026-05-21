"""``player_blind`` enrichment.

awpy 2.x's ``Demo.flashes`` returns empty even when the demo has
``player_blind`` events. We pull the raw events via demoparser2,
backfill ``round_num`` / ``is_teammate`` / ``entity_id`` once rounds
and rosters are built downstream.
"""

from __future__ import annotations

from typing import Any

from app.analysis.core.awpy import (
    ROUND_END_TICK_VARIANTS,
    ROUND_NUM_VARIANTS,
    ROUND_START_TICK_VARIANTS,
    AwpyColumn,
)
from app.analysis.core.pick import pick_col
from app.analysis.core.values import GrenadeType
from app.analysis.core.side import Side


def finalise_player_blind(df: Any) -> Any:
    """Normalise the ``player_blind`` DataFrame columns.

    Columns produced: ``round_num``, ``tick``, ``attacker_steamid``,
    ``flashed_steamid``, ``blind_duration``, ``is_teammate``. ``round_num``
    and ``is_teammate`` are placeholders here (0 and False); they get
    filled by ``enrich_flashes`` once rounds and rosters are available.
    """
    if df is None or len(df) == 0:
        return None
    import polars as pl

    pl_df = pl.from_pandas(df)
    if AwpyColumn.USER_STEAMID.value in pl_df.columns:
        pl_df = pl_df.rename(
            {AwpyColumn.USER_STEAMID.value: AwpyColumn.FLASHED_STEAMID.value}
        )
    if AwpyColumn.ROUND_NUM.value not in pl_df.columns:
        pl_df = pl_df.with_columns(pl.lit(0).alias(AwpyColumn.ROUND_NUM.value))
    if "is_teammate" not in pl_df.columns:
        pl_df = pl_df.with_columns(pl.lit(False).alias("is_teammate"))
    return pl_df


# Window for attributing a ``player_blind`` event to a flashbang projectile
# entity. A chain-throw of two flashbangs by the same player can detonate
# within milliseconds; nearest detonation tick within this window wins.
_FLASH_ATTRIBUTION_WINDOW_TICKS = 3 * 64


def enrich_flashes(
    flashes_df: Any,
    rounds_df: Any,
    rosters: dict[int, dict[int, Side]],
    grenades_df: Any = None,
) -> Any:
    """Backfill ``round_num`` / ``is_teammate`` / ``entity_id`` on flashes.

    The raw ``player_blind`` event from demoparser2 doesn't carry any of:
      * ``round_num`` — derived from the flash tick + each round's
        ``start_tick``/``end_tick``.
      * ``is_teammate`` — derived from attacker/victim sides in the
        per-round rosters. Self-flashes get ``is_teammate=False`` so
        downstream code can special-case them by matching steam_ids.
      * ``entity_id`` — projectile entity index from the normalised
        grenades dataframe. Correlated by ``(round, thrower)`` + nearest
        detonation tick within ``_FLASH_ATTRIBUTION_WINDOW_TICKS``. ``None``
        if no plausible flashbang is found in the window.
    """
    if flashes_df is None or rounds_df is None:
        return flashes_df

    import polars as pl

    start_col = pick_col(rounds_df, *ROUND_START_TICK_VARIANTS)
    end_col = pick_col(rounds_df, *ROUND_END_TICK_VARIANTS)
    round_col = pick_col(rounds_df, *ROUND_NUM_VARIANTS) or AwpyColumn.ROUND_NUM.value
    if start_col is None or end_col is None:
        return flashes_df

    windows = [
        (int(r[start_col]), int(r[end_col]), int(r[round_col]))
        for r in rounds_df.iter_rows(named=True)
        if r.get(start_col) is not None
        and r.get(end_col) is not None
        and r.get(round_col) is not None
    ]
    windows.sort(key=lambda w: w[0])

    def _round_for_tick(tick: int) -> int:
        # Linear scan: O(rounds) per flash, but rounds≤30 and flashes≤300.
        for start, end, rn in windows:
            if start <= tick <= end:
                return rn
        return 0

    # Build (round, thrower) -> [(entity_id, tick_land)] for flashbang
    # projectiles so we can attribute each player_blind to a specific entity.
    flashbang_index: dict[tuple[int, int], list[tuple[int, int]]] = {}
    gtype = AwpyColumn.GRENADE_TYPE.value
    if grenades_df is not None and gtype in grenades_df.columns:
        for g in grenades_df.iter_rows(named=True):
            if (g.get(gtype) or "") != GrenadeType.FLASHBANG.value:
                continue
            rn = g.get(AwpyColumn.ROUND_NUM.value)
            thrower = g.get(AwpyColumn.THROWER_STEAMID.value)
            ent = g.get(AwpyColumn.ENTITY_ID.value)
            tick_land = g.get("tick_land")
            if rn is None or thrower is None or ent is None or tick_land is None:
                continue
            key = (int(rn), int(thrower))
            flashbang_index.setdefault(key, []).append((int(ent), int(tick_land)))

    flash_rows = list(flashes_df.iter_rows(named=True))
    enriched_rounds: list[int] = []
    enriched_team: list[bool] = []
    enriched_entity: list[int | None] = []
    for row in flash_rows:
        tick = row.get(AwpyColumn.TICK.value)
        rn = _round_for_tick(int(tick)) if tick is not None else 0
        enriched_rounds.append(rn)

        attacker = row.get(AwpyColumn.ATTACKER_STEAMID.value)
        victim = row.get(AwpyColumn.FLASHED_STEAMID.value)
        roster = rosters.get(rn, {})
        a_side = roster.get(int(attacker)) if attacker is not None else None
        v_side = roster.get(int(victim)) if victim is not None else None
        is_team = (
            a_side is not None
            and v_side is not None
            and a_side == v_side
            and attacker is not None
            and victim is not None
            and int(attacker) != int(victim)  # self-flash is not a teammate flash
        )
        enriched_team.append(is_team)

        ent_id: int | None = None
        if attacker is not None and tick is not None:
            candidates = flashbang_index.get((rn, int(attacker)))
            if candidates:
                flash_tick = int(tick)
                best_delta = _FLASH_ATTRIBUTION_WINDOW_TICKS + 1
                for entity_id, detonate_tick in candidates:
                    delta = abs(flash_tick - detonate_tick)
                    if delta < best_delta:
                        best_delta = delta
                        ent_id = entity_id
        enriched_entity.append(ent_id)

    return flashes_df.with_columns(
        [
            pl.Series(AwpyColumn.ROUND_NUM.value, enriched_rounds, dtype=pl.Int64),
            pl.Series("is_teammate", enriched_team, dtype=pl.Boolean),
            pl.Series(AwpyColumn.ENTITY_ID.value, enriched_entity, dtype=pl.Int64),
        ]
    )


__all__ = ["enrich_flashes", "finalise_player_blind"]
