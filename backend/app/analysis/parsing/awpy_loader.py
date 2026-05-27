"""Drives awpy + demoparser2 to produce a ``ParsedDemo``.

This is the sole entry point for the parsing layer. Imports awpy and
demoparser2 lazily so unit tests that don't exercise the parser don't
have to pull them in.
"""

from __future__ import annotations

from typing import Any

from app.analysis.core.awpy import AwpyEvent, AwpyFrame
from app.analysis.parsing.flashes import finalise_player_blind
from app.analysis.parsing.grenades import normalise_grenades
from app.analysis.parsing.parsed_demo import EXTRA_PLAYER_PROPS, ParsedDemo


def parse_demo(path: str) -> ParsedDemo:
    """Load a `.dem` file via awpy and return a normalised ``ParsedDemo``.

    Runs sync (awpy is sync). The parser-worker calls this via
    ``asyncio.to_thread`` to keep its event loop responsive.
    """
    from awpy import Demo
    from demoparser2 import DemoParser

    _ensure_awpy_empty_grenade_patch()

    demo = Demo(path)
    demo.parse(player_props=EXTRA_PLAYER_PROPS)

    # awpy's ``.flashes`` returns empty for ``player_blind`` events; we
    # also need ``item_purchase`` and ``item_pickup`` for badge data.
    # ``parse_events([...])`` returns all three in a single pass (~3x
    # cheaper than per-event calls — each would otherwise walk the file).
    parser = DemoParser(path)
    events_by_name = _parse_events_batched(
        parser,
        [
            AwpyEvent.PLAYER_BLIND.value,
            AwpyEvent.ITEM_PURCHASE.value,
            AwpyEvent.ITEM_PICKUP.value,
            # weapon_fire is the throw-count source: awpy's grenades/shots
            # tables drop or mis-attribute events for players who reconnect
            # mid-match (same class of bug as Demo.flashes). demoparser2 keys
            # on the stable SteamID, so we count throws from it directly.
            AwpyEvent.WEAPON_FIRE.value,
        ],
    )
    flashes = finalise_player_blind(events_by_name.get(AwpyEvent.PLAYER_BLIND.value))
    item_purchases = _to_polars_or_none(events_by_name.get(AwpyEvent.ITEM_PURCHASE.value))
    item_pickups = _to_polars_or_none(events_by_name.get(AwpyEvent.ITEM_PICKUP.value))
    weapon_fire = _to_polars_or_none(events_by_name.get(AwpyEvent.WEAPON_FIRE.value))

    return ParsedDemo(
        kills=_attr_or_none(demo, AwpyFrame.KILLS.value),
        damages=_attr_or_none(demo, AwpyFrame.DAMAGES.value),
        grenades=normalise_grenades(_attr_or_none(demo, AwpyFrame.GRENADES.value)),
        smokes=_attr_or_none(demo, AwpyFrame.SMOKES.value),
        infernos=_attr_or_none(demo, AwpyFrame.INFERNOS.value),
        flashes=flashes,
        shots=_attr_or_none(demo, AwpyFrame.SHOTS.value),
        weapon_fire=weapon_fire,
        footsteps=_attr_or_none(demo, AwpyFrame.FOOTSTEPS.value),
        rounds=_attr_or_none(demo, AwpyFrame.ROUNDS.value),
        ticks=_attr_or_none(demo, AwpyFrame.TICKS.value),
        bomb=_attr_or_none(demo, AwpyFrame.BOMB.value),
        item_purchases=item_purchases,
        item_pickups=item_pickups,
        header=_header_to_dict(getattr(demo, "header", {})),
    )


def _parse_events_batched(parser: Any, event_names: list[str]) -> dict[str, Any]:
    """Parse multiple events in a single demoparser2 pass.

    Returns ``{event_name: pandas.DataFrame}``. Missing or empty events
    are absent from the dict.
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
    """Convert a pandas DataFrame to Polars; pass through ``None``."""
    if df is None or len(df) == 0:
        return None
    import polars as pl

    return pl.from_pandas(df)


def _attr_or_none(obj: Any, name: str) -> Any:
    """awpy occasionally returns an empty DataFrame OR raises when the
    underlying event isn't present (e.g. ``demo.footsteps`` raises KeyError
    when the demo has no ``player_sound`` events). Treat all those
    uniformly as "table absent".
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


_AWPY_GRENADE_PATCHED = False


def _ensure_awpy_empty_grenade_patch() -> None:
    """Wrap ``awpy.Demo.parse_grenades`` for the zero-grenade demo case.

    demoparser2's ``parse_grenades()`` returns a DataFrame with **zero
    rows AND zero columns** when no grenades were thrown in the demo
    (verified empirically on a 2-round CS2 demo with 20k+ ticks — the
    demo itself is fine, demoparser2 just drops the schema). awpy 2.x's
    ``Demo.parse_grenades`` then calls ``.select("thrower_steamid", ...)``
    on the 0-column frame and raises ``ColumnNotFoundError``, which
    aborts the entire ``Demo.parse()`` call. Even if we let parse_grenades
    return an empty frame, awpy's ``parse()`` immediately runs
    ``self.grenades.filter(pl.col("tick").is_in(self.in_play_ticks))``
    and trips on the missing ``tick`` column.

    The fix: return an empty Polars DataFrame **with the expected schema**
    (matching awpy.Demo.parse_grenades' returned columns), so the
    downstream ``.filter`` is a no-op instead of an exception.
    ``_attr_or_none`` then maps the empty frame to ``None`` and the
    persistence layer's existing "table absent" handling takes over.
    """
    global _AWPY_GRENADE_PATCHED
    if _AWPY_GRENADE_PATCHED:
        return
    from awpy import Demo
    import polars as pl

    # Schema mirrors awpy.Demo.parse_grenades' final .select(...) list.
    empty_schema = {
        "thrower_steamid": pl.Utf8,
        "thrower": pl.Utf8,
        "grenade_type": pl.Utf8,
        "tick": pl.Int64,
        "X": pl.Float64,
        "Y": pl.Float64,
        "Z": pl.Float64,
        "entity_id": pl.Int64,
    }
    original = Demo.parse_grenades

    def _safe_parse_grenades(self: Any) -> Any:
        try:
            return original(self)
        except pl.exceptions.ColumnNotFoundError:
            return pl.DataFrame(schema=empty_schema)

    Demo.parse_grenades = _safe_parse_grenades
    _AWPY_GRENADE_PATCHED = True


def _header_to_dict(header: Any) -> dict[str, Any]:
    """awpy's header is sometimes a model, sometimes a dict — normalise it."""
    if isinstance(header, dict):
        return dict(header)
    if hasattr(header, "model_dump"):  # pydantic v2
        return dict(header.model_dump())
    if hasattr(header, "__dict__"):
        return dict(header.__dict__)
    return {}


__all__ = ["parse_demo"]
