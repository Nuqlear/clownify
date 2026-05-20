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
from typing import Any

# Extra player-level properties to extract from the per-tick state. These
# unlock per-buy-state K/D, money tracking, and armor-aware metrics.
# Names match demoparser2's property catalog. Some get renamed by awpy on
# ingestion (e.g. ``armor_value`` → ``armor``).
EXTRA_PLAYER_PROPS = [
    "current_equip_value",
    "round_start_equip_value",
    "balance",
    "armor_value",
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
    header: dict[str, Any] = field(default_factory=dict)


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

    # awpy 2.x's `.flashes` returns an empty DataFrame even when
    # ``player_blind`` events are in the demo. Bypass it and read the
    # underlying event directly. We pay one extra full-file parse here;
    # not ideal but acceptable while we wait for awpy to fix this.
    flashes = _read_player_blind(DemoParser(path))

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
        header=_header_to_dict(getattr(demo, "header", {})),
    )


def _read_player_blind(parser: Any) -> Any:
    """Pull the ``player_blind`` event into a Polars DataFrame.

    Columns produced match what downstream code expects:
      ``round_num``, ``tick``, ``attacker_steamid``, ``flashed_steamid``,
      ``blind_duration``. (We rename ``user_steamid`` → ``flashed_steamid``
      for clarity.)
    """
    try:
        df = parser.parse_event("player_blind")
    except Exception:
        return None
    if df is None or len(df) == 0:
        return None

    import polars as pl

    pl_df = pl.from_pandas(df)
    if "user_steamid" in pl_df.columns:
        pl_df = pl_df.rename({"user_steamid": "flashed_steamid"})
    # demoparser2's event tables don't carry round_num by default; we add
    # round_num=0 so downstream code that filters on it still finds rows.
    # Per-round attribution for flash effects is best-effort anyway since
    # they cross round boundaries rarely.
    if "round_num" not in pl_df.columns:
        pl_df = pl_df.with_columns(pl.lit(0).alias("round_num"))
    return pl_df


def _normalise_grenades(df: Any) -> Any:
    """Collapse awpy's per-tick grenade rows into one row per throw.

    Strategy:
      1. Filter to ``*Projectile`` rows (the in-flight phase). The
         non-projectile rows are per-tick samples of the grenade in a
         player's inventory and inflate the table to ~1.5M rows.
      2. Group by (round_num, entity_id) — each entity_id is one specific
         grenade instance within a round.
      3. Take the earliest tick per group as the throw moment.
      4. Normalise ``grenade_type`` from awpy's class names
         (``CFlashbangProjectile`` etc.) to short lowercase tokens.

    Brings ~1.5M rows down to ~700 for a normal match.
    """
    if df is None:
        return None
    if "grenade_type" not in df.columns or "entity_id" not in df.columns:
        return df

    import polars as pl

    df = df.filter(df["grenade_type"].str.contains("Projectile"))
    if df.is_empty():
        return None

    df = (
        df.sort("tick")
        .group_by(["round_num", "entity_id"])
        .agg(
            [
                pl.col("tick").first(),
                pl.col("grenade_type").first(),
                pl.col("thrower_steamid").first(),
                pl.col("X").first(),
                pl.col("Y").first(),
                pl.col("Z").first(),
            ]
        )
    )
    df = df.with_columns(
        pl.col("grenade_type").map_elements(_normalise_grenade_type, return_dtype=pl.Utf8)
    )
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


__all__ = ["ParsedDemo", "parse_demo", "EXTRA_PLAYER_PROPS"]
