"""awpy demo parser → structured intermediate representation.

We don't expose raw awpy quirks beyond this module — downstream code
(stats, persistence, highlights) consumes the typed ``ParsedDemo``
dataclass. This is also where awpy schema drift gets normalised:

  * ``grenades``: awpy's raw table has one row per ACTIVE TICK per grenade
    (1.5M rows in a real match). We dedupe to one row per grenade THROW
    by filtering to ``*Projectile`` rows and grouping by (round, entity_id).
    The normalised ``grenade_type`` is lowercase: smoke / hegrenade /
    flashbang / molotov / incendiary / decoy.

  * ``flashes``: awpy 2.x's ``Demo.flashes`` property silently returns an
    empty DataFrame even when ``player_blind`` events are in the demo.
    We bypass it and read ``player_blind`` directly via demoparser2.

  * ``ticks``: by default awpy ticks have no economy columns. We pass
    explicit ``player_props`` to ``Demo.parse()`` to also extract
    ``current_equip_value``, ``round_start_equip_value``, ``balance``,
    ``armor_value``. The economy stat computer reads these.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, NamedTuple

# Extra player-level properties to extract from the per-tick state. These
# unlock per-buy-state K/D, money tracking, and armor-aware metrics.
# Names match demoparser2's property catalog. Some get renamed by awpy on
# ingestion (e.g. ``armor_value`` → ``armor``).
EXTRA_PLAYER_PROPS = [
    "current_equip_value",
    "round_start_equip_value",
    "balance",
    "armor_value",
    # Replay needs facing direction (yaw) per snapshot and a per-tick alive
    # flag — without yaw every dot points east; without is_alive the replay
    # has to reconstruct death state from the kills table which can't see
    # disconnects / suicides outside the kill events.
    "yaw",
    "pitch",
    "is_alive",
]


@dataclass
class ParsedDemo:
    """awpy output after normalisation; passed to stats + persistence layers.

    Each attribute is a Polars DataFrame (or None when awpy didn't surface
    that table for the demo). Use ``.is_empty()`` to test for empty tables
    after parsing.
    """

    kills: Any = None
    damages: Any = None
    grenades: Any = None  # deduped + normalised — one row per throw
    smokes: Any = None
    infernos: Any = None
    flashes: Any = None  # populated from player_blind via demoparser2
    shots: Any = None
    footsteps: Any = None
    rounds: Any = None
    ticks: Any = None  # carries current_equip_value, round_start_equip_value, balance, armor
    bomb: Any = None
    # demoparser2 ``item_purchase`` events — source for No Kit badge.
    # Columns: tick, user_steamid, item.
    item_purchases: Any = None
    # demoparser2 ``item_pickup`` events filtered to non-throwables — source
    # for the Sugar Daddy badge (count of weapons dropped to teammates).
    # Columns: tick, user_steamid, item.
    item_pickups: Any = None
    header: dict[str, Any] = field(default_factory=dict)


def read_match_type(path: str) -> str | None:
    """Classify a downloaded demo as Premier / Competitive / Wingman.

    Reads one tick of ``CCSPlayerController.m_iCompetitiveRankType`` via
    demoparser2 — orders of magnitude cheaper than a full awpy parse, so
    the parser-worker can run this before deciding whether to commit to
    the heavy parse path. The rank-type integer is set per-player at the
    queue level the match was played in:

      11 → Premier (CS Rating)
      12 → Competitive (skill groups 0–18)
       7 → Wingman
       other / missing → unknown

    Returns one of ``"premier" / "competitive" / "wingman" / "unknown"``
    or ``None`` if the demo file can't be parsed at all.
    """
    from demoparser2 import DemoParser

    try:
        parser = DemoParser(path)
        # Tick 1024 is comfortably past warmup but well before any natural
        # CS2 match ends. Players join the controller entity at match start;
        # the rank-type field is set as soon as the match is reserved.
        df = parser.parse_ticks(
            ["CCSPlayerController.m_iCompetitiveRankType"],
            ticks=[1024],
        )
    except BaseException as e:  # noqa: BLE001
        # demoparser2 surfaces malformed/empty demos as ``pyo3_runtime.
        # PanicException``, which subclasses BaseException rather than
        # Exception — a bare ``except Exception`` would miss it. We do want
        # to keep KeyboardInterrupt / SystemExit propagating.
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        return None
    if df is None or df.empty:
        return None
    col = "CCSPlayerController.m_iCompetitiveRankType"
    if col not in df.columns:
        return None
    values = df[col].dropna()
    if values.empty:
        return None
    # All 10 players in a single match share the same rank_type; use mode
    # to ride out any single-player oddities (e.g. private profile).
    rank_type = int(values.mode().iloc[0])
    return {11: "premier", 12: "competitive", 7: "wingman"}.get(rank_type, "unknown")


class PremierRatingProbe(NamedTuple):
    """Per-player Premier rating snapshot pulled from one demo tick.

    The demo only carries the pre-match value plus three candidate
    post-match values — one per possible outcome. The actual post-match
    rating is whichever ``predicted_*`` matches the team's actual outcome;
    that resolution happens in the persistence layer where round meta and
    starting side are already available.
    """

    rating_before: int | None
    predicted_win: int | None
    predicted_loss: int | None
    predicted_tie: int | None


def read_premier_ratings(path: str) -> dict[int, PremierRatingProbe]:
    """Read per-player Premier rating + predicted post-match deltas.

    Returns ``{steam_id: PremierRatingProbe}`` for every player whose
    ``m_iCompetitiveRanking`` came back as a positive integer. Empty dict
    on parse failure, when the demo isn't Premier (the columns will be 0
    or missing), or when CS2 has renamed the underlying properties.

    CS2 sets ``CCSPlayerController.m_iCompetitiveRanking`` and the three
    ``..._RankingPredicted_{Win,Loss,Tie}`` companions per player as soon
    as the match is reserved; the values stay constant for the whole
    demo (the post-match update happens after broadcast ends). So we
    sample at the same anchor tick used by ``read_match_type``.
    """
    from demoparser2 import DemoParser

    cols = (
        "CCSPlayerController.m_iCompetitiveRanking",
        "CCSPlayerController.m_iCompetitiveRankingPredicted_Win",
        "CCSPlayerController.m_iCompetitiveRankingPredicted_Loss",
        "CCSPlayerController.m_iCompetitiveRankingPredicted_Tie",
    )
    try:
        parser = DemoParser(path)
        df = parser.parse_ticks(list(cols), ticks=[1024])
    except BaseException as e:  # noqa: BLE001 — demoparser2 panics aren't Exception
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        return {}
    if df is None or df.empty:
        return {}
    if "steamid" not in df.columns or not all(c in df.columns for c in cols):
        return {}

    def _coerce(val: object) -> int | None:
        # NaN, None, non-numeric, and 0 (CS2's "no rating yet" sentinel)
        # all collapse to None so a missing rating doesn't masquerade as 0.
        # pandas .tolist() yields native int / float / None, so the
        # isinstance check covers all real inputs.
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return None
        try:
            n = int(val)
        except (ValueError, OverflowError):  # float('nan'), float('inf')
            return None
        return n if n > 0 else None

    # Column-wise iteration on purpose: iterrows() upcasts every value in a
    # row to one common dtype, so a float NaN in the ranking column would
    # collapse steamid to float64 and shave the bottom bits off the 64-bit
    # ID. Pulling each column as a list keeps each value in its native dtype.
    sids = df["steamid"].tolist()
    befores = df[cols[0]].tolist()
    wins = df[cols[1]].tolist()
    losses = df[cols[2]].tolist()
    ties = df[cols[3]].tolist()
    out: dict[int, PremierRatingProbe] = {}
    for i, sid in enumerate(sids):
        if sid is None:
            continue
        try:
            steam_id = int(sid)
        except (TypeError, ValueError):
            continue
        probe = PremierRatingProbe(
            rating_before=_coerce(befores[i]),
            predicted_win=_coerce(wins[i]),
            predicted_loss=_coerce(losses[i]),
            predicted_tie=_coerce(ties[i]),
        )
        if any(v is not None for v in probe):
            out[steam_id] = probe
    return out


def parse_demo(path: str) -> ParsedDemo:
    """Load a `.dem` file via awpy and return a normalised ParsedDemo.

    Runs sync (awpy is sync). The parser-worker calls this via
    ``asyncio.to_thread`` to keep its event loop responsive.
    """
    # Imported lazily so unit tests that don't exercise the parser don't
    # have to drag in awpy/demoparser2.
    from awpy import Demo
    from demoparser2 import DemoParser

    demo = Demo(path)
    demo.parse(player_props=EXTRA_PLAYER_PROPS)

    # awpy 2.x's `.flashes` returns empty for ``player_blind`` events;
    # we also need ``item_purchase`` and ``item_pickup`` for badge data.
    # demoparser2's ``parse_events([...])`` returns all three in a single
    # pass — ~3× cheaper than calling ``parse_event`` per event since
    # each call would otherwise walk the file. Result is a list of
    # ``(event_name, pandas_df)`` tuples.
    parser = DemoParser(path)
    events_by_name = _parse_events_batched(
        parser, ["player_blind", "item_purchase", "item_pickup"]
    )
    flashes = _finalise_player_blind(events_by_name.get("player_blind"))
    item_purchases = _to_polars_or_none(events_by_name.get("item_purchase"))
    item_pickups = _to_polars_or_none(events_by_name.get("item_pickup"))

    return ParsedDemo(
        kills=_attr_or_none(demo, "kills"),
        damages=_attr_or_none(demo, "damages"),
        grenades=_normalise_grenades(_attr_or_none(demo, "grenades")),
        smokes=_attr_or_none(demo, "smokes"),
        infernos=_attr_or_none(demo, "infernos"),
        flashes=flashes,
        shots=_attr_or_none(demo, "shots"),
        footsteps=_attr_or_none(demo, "footsteps"),
        rounds=_attr_or_none(demo, "rounds"),
        ticks=_attr_or_none(demo, "ticks"),
        bomb=_attr_or_none(demo, "bomb"),
        item_purchases=item_purchases,
        item_pickups=item_pickups,
        header=_header_to_dict(getattr(demo, "header", {})),
    )


def _parse_events_batched(parser: Any, event_names: list[str]) -> dict[str, Any]:
    """Parse multiple events in a single demoparser2 pass.

    Returns ``{event_name: pandas.DataFrame}``. Missing or empty events
    are simply absent from the dict. ``parse_events`` returns a list of
    ``(event_name, df)`` tuples; we transpose into a dict for convenient
    keyed access.
    """
    try:
        results = parser.parse_events(event_names)
    except Exception:
        return {}
    out: dict[str, Any] = {}
    for entry in results or []:
        try:
            name, df = entry
        except (TypeError, ValueError):
            continue
        if df is None or len(df) == 0:
            continue
        out[name] = df
    return out


def _to_polars_or_none(df: Any) -> Any:
    """Convert a pandas DataFrame to Polars; pass through None."""
    if df is None or len(df) == 0:
        return None
    import polars as pl

    return pl.from_pandas(df)


def _finalise_player_blind(df: Any) -> Any:
    """Normalise the ``player_blind`` DataFrame columns to what
    downstream code expects.

    Columns produced: ``round_num``, ``tick``, ``attacker_steamid``,
    ``flashed_steamid``, ``blind_duration``, ``is_teammate``. ``round_num``
    and ``is_teammate`` are placeholders here (0 and False); they get
    filled in by ``enrich_flashes`` once rounds and rosters are built
    downstream — demoparser2's player_blind event doesn't carry either
    natively.
    """
    if df is None or len(df) == 0:
        return None
    import polars as pl

    pl_df = pl.from_pandas(df)
    if "user_steamid" in pl_df.columns:
        pl_df = pl_df.rename({"user_steamid": "flashed_steamid"})
    if "round_num" not in pl_df.columns:
        pl_df = pl_df.with_columns(pl.lit(0).alias("round_num"))
    if "is_teammate" not in pl_df.columns:
        pl_df = pl_df.with_columns(pl.lit(False).alias("is_teammate"))
    return pl_df


# Window for attributing a ``player_blind`` event to a flashbang projectile
# entity. A chain-throw of two flashbangs by the same player can detonate
# within milliseconds; we pick the nearest detonation tick within this
# window. Match the value the read-path heuristic used historically.
_FLASH_ATTRIBUTION_WINDOW_TICKS = 3 * 64


def enrich_flashes(
    flashes_df: Any,
    rounds_df: Any,
    rosters: dict[int, dict[int, str]],
    grenades_df: Any = None,
) -> Any:
    """Backfill ``round_num``, ``is_teammate`` and ``entity_id`` on flashes.

    The raw ``player_blind`` event from demoparser2 doesn't carry any of:
      * ``round_num`` — derived from the flash tick + each round's
        ``start_tick``/``end_tick`` from awpy's rounds dataframe.
      * ``is_teammate`` — derived from the attacker/victim sides in the
        per-round rosters built by ``team_rosters.build_team_rosters``.
        Self-flashes get ``is_teammate=False`` so downstream code can
        special-case them by matching steam_ids.
      * ``entity_id`` — projectile entity index from the normalised
        grenades dataframe. Correlated by ``(round, thrower)`` + nearest
        detonation tick within ``_FLASH_ATTRIBUTION_WINDOW_TICKS``. Lets
        the read path link a flash row back to its grenade via a single
        index lookup. ``None`` if no plausible flashbang is found within
        the window (or grenades_df was not supplied).

    All three fixes land in one pass so callers (stats computation,
    persistence) get a self-describing dataframe. If we can't determine
    a round (tick outside any round window — warm-up, overtime gap) we
    leave round_num=0; is_teammate then stays False, which keeps the
    flash classified as "enemy" — same fallback as before.
    """
    if flashes_df is None or rounds_df is None:
        return flashes_df

    import polars as pl

    # Build (start_tick, end_tick, round_num) windows from awpy's rounds df.
    # We tolerate column-name drift the same way round_meta does.
    start_col = "start_tick" if "start_tick" in rounds_df.columns else "start"
    end_col = "end_tick" if "end_tick" in rounds_df.columns else (
        "official_end" if "official_end" in rounds_df.columns else "end"
    )
    round_col = "round_num" if "round_num" in rounds_df.columns else "round_number"
    if start_col not in rounds_df.columns or end_col not in rounds_df.columns:
        return flashes_df

    windows = [
        (int(r[start_col]), int(r[end_col]), int(r[round_col]))
        for r in rounds_df.iter_rows(named=True)
        if r.get(start_col) is not None and r.get(end_col) is not None and r.get(round_col) is not None
    ]
    windows.sort(key=lambda w: w[0])

    def _round_for_tick(tick: int) -> int:
        # Linear scan — O(rounds) per flash, but rounds≤30, flashes≤300.
        for start, end, rn in windows:
            if start <= tick <= end:
                return rn
        return 0

    # Build (round, thrower) -> [(entity_id, tick_land)] for flashbang projectiles
    # so we can attribute each player_blind event to a specific entity.
    flashbang_index: dict[tuple[int, int], list[tuple[int, int]]] = {}
    if grenades_df is not None and "grenade_type" in grenades_df.columns:
        for g in grenades_df.iter_rows(named=True):
            if (g.get("grenade_type") or "") != "flashbang":
                continue
            rn = g.get("round_num")
            thrower = g.get("thrower_steamid")
            ent = g.get("entity_id")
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
        tick = row.get("tick")
        rn = _round_for_tick(int(tick)) if tick is not None else 0
        enriched_rounds.append(rn)

        attacker = row.get("attacker_steamid")
        victim = row.get("flashed_steamid")
        roster = rosters.get(rn, {})
        a_side = roster.get(int(attacker)) if attacker is not None else None
        v_side = roster.get(int(victim)) if victim is not None else None
        is_team = (
            a_side is not None and v_side is not None and a_side == v_side
            and attacker is not None and victim is not None
            and int(attacker) != int(victim)  # self-flash is not a teammate flash
        )
        enriched_team.append(is_team)

        # Attribute this player_blind to one flashbang entity. Nearest
        # detonation tick to the flash tick within the window wins.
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

    return flashes_df.with_columns([
        pl.Series("round_num", enriched_rounds, dtype=pl.Int64),
        pl.Series("is_teammate", enriched_team, dtype=pl.Boolean),
        pl.Series("entity_id", enriched_entity, dtype=pl.Int64),
    ])


def _normalise_grenades(df: Any) -> Any:
    """Collapse awpy's per-tick grenade rows into one row per throw, with
    the full in-flight trajectory + landing position attached.

    Strategy:
      1. Filter to ``*Projectile`` rows (the in-flight phase). The
         non-projectile rows are per-tick samples of the grenade in a
         player's inventory and inflate the table to ~1.5M rows.
      2. Group by (round_num, entity_id) — each entity_id is one specific
         grenade instance within a round.
      3. Per group, take the earliest tick's position as the throw, the
         latest tick's position as the landing, and the full
         (tick, x, y, z) sequence as the trajectory.
      4. Normalise ``grenade_type`` from awpy's class names
         (``CFlashbangProjectile`` etc.) to short lowercase tokens.

    Brings ~1.5M rows down to ~700 for a normal match. Each row carries a
    ``trajectory`` column (list of structs) — the persistence layer
    converts that to a JSON column on the grenades table.
    """
    if df is None:
        return None
    if "grenade_type" not in df.columns or "entity_id" not in df.columns:
        return df

    import polars as pl

    df = df.filter(df["grenade_type"].str.contains("Projectile"))
    if df.is_empty():
        return None

    df = df.sort("tick")
    df = (
        df.group_by(["round_num", "entity_id"])
        .agg(
            [
                pl.col("tick").first().alias("tick"),
                pl.col("tick").last().alias("tick_land"),
                pl.col("grenade_type").first(),
                pl.col("thrower_steamid").first(),
                pl.col("X").first().alias("throw_x"),
                pl.col("Y").first().alias("throw_y"),
                pl.col("Z").first().alias("throw_z"),
                pl.col("X").last().alias("land_x"),
                pl.col("Y").last().alias("land_y"),
                pl.col("Z").last().alias("land_z"),
                pl.struct(["tick", "X", "Y", "Z"]).alias("trajectory"),
            ]
        )
    )
    df = df.with_columns(
        pl.col("grenade_type").map_elements(_normalise_grenade_type, return_dtype=pl.Utf8)
    )
    # Forward-compat aliases that downstream code already reads.
    df = df.rename({"throw_x": "X", "throw_y": "Y", "throw_z": "Z"})
    return df


def _normalise_grenade_type(raw: str) -> str:
    """Map awpy's class-style names to clean lowercase types."""
    if not isinstance(raw, str):
        return "unknown"
    r = raw.lower()
    if "flash" in r:
        return "flashbang"
    if "smoke" in r:
        return "smoke"
    if "incendiary" in r:
        return "incendiary"
    if "molotov" in r:
        return "molotov"
    if "he" in r and "grenade" in r:
        return "hegrenade"
    if "decoy" in r:
        return "decoy"
    return raw[:32]


def _attr_or_none(obj: Any, name: str) -> Any:
    """awpy occasionally returns an empty DataFrame OR raises when the
    underlying event isn't present in the demo (e.g. ``demo.footsteps`` raises
    KeyError when the demo has no `player_sound` events). Treat all those
    cases uniformly as "table absent".
    """
    try:
        df = getattr(obj, name, None)
    except (KeyError, AttributeError):
        return None
    if df is None:
        return None
    try:
        if df.is_empty():
            return None
    except AttributeError:
        return df
    return df


def _header_to_dict(header: Any) -> dict[str, Any]:
    """awpy's header is sometimes a model, sometimes a dict — normalise it."""
    if isinstance(header, dict):
        return dict(header)
    if hasattr(header, "model_dump"):  # pydantic v2
        return dict(header.model_dump())
    if hasattr(header, "__dict__"):
        return dict(header.__dict__)
    return {}


__all__ = ["ParsedDemo", "parse_demo", "enrich_flashes", "EXTRA_PLAYER_PROPS"]
