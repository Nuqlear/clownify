"""Runtime-mutable config backed by the `config` table.

Currently only the steady-state match-fetch interval lives here; future
runtime knobs (e.g. polling concurrency, retention windows) will follow the
same pattern.
"""

from __future__ import annotations

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.config import ConfigEntry
from app.settings import get_settings

MATCH_FETCH_INTERVAL_KEY = "match_fetch_interval_seconds"


async def get_match_fetch_interval(db: AsyncSession) -> int:
    """Return the live match-fetch interval in seconds.

    Falls back to the env-var default if the row hasn't been written yet.
    """
    row = await db.get(ConfigEntry, MATCH_FETCH_INTERVAL_KEY)
    if row is None:
        return get_settings().match_fetch_interval_seconds
    try:
        return int(row.value)
    except ValueError:
        return get_settings().match_fetch_interval_seconds


async def set_match_fetch_interval(db: AsyncSession, seconds: int) -> int:
    """Persist a new match-fetch interval. Returns the value actually stored."""
    stmt = (
        pg_insert(ConfigEntry)
        .values(key=MATCH_FETCH_INTERVAL_KEY, value=str(seconds))
        .on_conflict_do_update(
            index_elements=[ConfigEntry.key],
            set_={"value": str(seconds)},
        )
    )
    await db.execute(stmt)
    await db.commit()
    return seconds


__all__ = ["get_match_fetch_interval", "set_match_fetch_interval"]
