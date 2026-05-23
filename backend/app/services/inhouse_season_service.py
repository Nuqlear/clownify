"""Inhouse season CRUD.

The single-active-season invariant lives at the database layer (partial
unique index ``inhouse_one_active_season`` on
``ended_at IS NULL``). The service guards the API-level error path with
explicit checks before insert/update so 409s have nice messages, but the
DB constraint is the source of truth — a concurrent insert race resolves
at the index.

Closing the active season does NOT cascade to lobbies-in-flight. The
single-concurrency-lobby invariant prevents a second lobby from starting
while one's running, so by the time admin closes the season there's no
active lobby (and if there were, admin can cancel it manually). The
parser-worker rating step always reads ``inhouse_lobbies.season_id`` so a
lobby created in season X but parsed after X closed still rates against
X (design D14).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inhouse_season import InhouseSeason


class SeasonStateError(Exception):
    """Raised when a season-state transition would violate the active-row invariant."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def get_active_season(db: AsyncSession) -> InhouseSeason | None:
    """Return the single active season (``ended_at IS NULL``), or None."""
    stmt = select(InhouseSeason).where(InhouseSeason.ended_at.is_(None))
    return (await db.execute(stmt)).scalar_one_or_none()


async def list_seasons(db: AsyncSession) -> list[InhouseSeason]:
    """All seasons, newest-started first (active row, if any, comes first)."""
    stmt = select(InhouseSeason).order_by(desc(InhouseSeason.started_at))
    return list((await db.execute(stmt)).scalars().all())


async def start_season(
    db: AsyncSession,
    *,
    created_by_steam_id: int,
) -> InhouseSeason:
    """Open a new season. Raises ``SeasonStateError`` if one's already open."""
    active = await get_active_season(db)
    if active is not None:
        raise SeasonStateError(
            f"cannot start a new season while season {active.id!r} is still open"
        )
    row = InhouseSeason(
        started_at=_now(),
        ended_at=None,
        created_by_steam_id=created_by_steam_id,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def close_active_season(db: AsyncSession) -> InhouseSeason:
    """Close the currently-active season. Raises if none open."""
    active = await get_active_season(db)
    if active is None:
        raise SeasonStateError("no active season to close")
    active.ended_at = _now()
    await db.commit()
    await db.refresh(active)
    return active


__all__ = [
    "SeasonStateError",
    "get_active_season",
    "list_seasons",
    "start_season",
    "close_active_season",
]
