"""Virtual-currency balance read endpoint.

  GET /api/players/:steam_id/balance   — balance + paginated ledger

Friend-visible (like the rest of a profile). Spending endpoints (cases,
upgrades) live in ``api/skins.py`` and act only on the calling player.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.skins import inventory_skin
from app.auth.dependencies import require_friend
from app.db import get_session
from app.models.player import Player
from app.schemas.skins import BalanceLedgerEntry, BalanceView, InventoryView
from app.services.balance_service import load_wallet
from app.services.skins_service import list_inventory

router = APIRouter(prefix="/api/players", tags=["economy"])


@router.get("/{steam_id}/balance", response_model=BalanceView)
async def player_balance(
    steam_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    before: int | None = Query(
        default=None, description="Keyset cursor: return ledger entries with id < before"
    ),
    topups_only: bool = Query(
        default=False, description="Only site-action top-ups (positive, excludes skin sales)"
    ),
    _: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> BalanceView:
    target = await db.get(Player, steam_id)
    if target is None or not target.is_friend:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="player not found")

    balance, entries = await load_wallet(
        db, steam_id=steam_id, limit=limit, before_id=before, topups_only=topups_only
    )
    next_cursor = entries[-1].id if len(entries) == limit else None
    return BalanceView(
        steam_id=str(steam_id),
        balance=balance,
        entries=[
            BalanceLedgerEntry(
                id=e.id,
                amount=e.amount,
                reason=e.reason,
                match_id=str(e.match_id) if e.match_id is not None else None,
                created_at=e.created_at,
            )
            for e in entries
        ],
        next_cursor=next_cursor,
    )


@router.get("/{steam_id}/inventory", response_model=InventoryView)
async def player_inventory(
    steam_id: int,
    _: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> InventoryView:
    target = await db.get(Player, steam_id)
    if target is None or not target.is_friend:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="player not found")

    rows = await list_inventory(db, steam_id=steam_id)
    return InventoryView(
        steam_id=str(steam_id),
        skins=[inventory_skin(skin, cat, equipped=equipped) for skin, cat, equipped in rows],
    )
