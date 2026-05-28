"""Skin catalog + equip endpoints.

  GET  /api/skins/catalog            — browse the catalog (filter weapon/tier)
  POST /api/skins/equip              — equip an owned skin (caller's own)
  POST /api/skins/unequip            — clear a weapon's equipped skin
  POST /api/skins/swap               — trade a skin for a cheaper one + refund

Inventory (``GET /api/players/:id/inventory``) and balance live in
``api/economy.py``. Gambling (cases / upgrades) lives in ``api/gambling.py``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_friend
from app.db import get_session
from app.settings import get_settings
from app.models.player import Player
from app.models.player_skin import PlayerSkin
from app.models.skin_catalog import SkinCatalog
from app.schemas.skins import (
    CatalogEntry,
    EconomyRules,
    EquipRequest,
    InventorySkin,
    SellAllRequest,
    SellAllResponse,
    SellRequest,
    SellResponse,
    SwapRequest,
    SwapResponse,
    UnequipRequest,
)
from app.services.skins_service import (
    CatalogEntryNotFoundError,
    InvalidSwapError,
    SkinNotEquippableError,
    SkinNotOwnedError,
    equip_skin,
    list_catalog,
    sell_skin,
    sell_skins,
    swap_skin,
    unequip_weapon,
)

router = APIRouter(prefix="/api/skins", tags=["skins"])


def catalog_entry(row: SkinCatalog) -> CatalogEntry:
    return CatalogEntry(
        id=row.id,
        weapon_defindex=row.weapon_defindex,
        weapon_name=row.weapon_name,
        paint_kit_id=row.paint_kit_id,
        display_name=row.display_name,
        rarity=row.rarity,
        tier=row.tier,
        price=row.price,
        wear_prices=row.wear_prices,
        image_url=row.image_url,
    )


def inventory_skin(skin: PlayerSkin, cat: SkinCatalog, *, equipped: bool) -> InventorySkin:
    return InventorySkin(
        id=skin.id,
        catalog=catalog_entry(cat),
        wear=skin.wear,
        seed=skin.seed,
        price=skin.price,
        stattrak=skin.stattrak,
        acquired_via=skin.acquired_via,
        equipped=equipped,
    )


@router.get("/economy-rules", response_model=EconomyRules)
async def get_economy_rules(
    _: Player = Depends(require_friend),
) -> EconomyRules:
    s = get_settings()
    return EconomyRules(
        enabled=s.economy_enabled,
        starter_balance=s.economy_starter_balance,
        win_payout=s.economy_win_payout,
        draw_payout=s.economy_draw_payout,
        crown_payout=s.economy_crown_payout,
        clown_payout=s.economy_clown_payout,
        vote_payout=s.economy_vote_payout,
        sell_ratio=s.skins_sell_ratio,
    )


@router.get("/catalog", response_model=list[CatalogEntry])
async def get_catalog(
    weapon_defindex: int | None = Query(default=None),
    tier: int | None = Query(default=None, ge=1, le=7),
    q: str | None = Query(default=None),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    order: str = Query(default="price_asc", pattern="^price_(asc|desc)$"),
    exclude_stickers: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> list[CatalogEntry]:
    rows = await list_catalog(
        db,
        weapon_defindex=weapon_defindex,
        tier=tier,
        q=q,
        min_price=min_price,
        max_price=max_price,
        order=order,
        exclude_stickers=exclude_stickers,
        limit=limit,
        offset=offset,
    )
    return [catalog_entry(r) for r in rows]


@router.post("/equip")
async def equip(
    req: EquipRequest,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    try:
        weapon_defindex = await equip_skin(
            db, steam_id=player.steam_id, player_skin_id=req.player_skin_id
        )
    except SkinNotOwnedError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="you don't own that skin")
    except SkinNotEquippableError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return {"equipped": True, "weapon_defindex": weapon_defindex}


@router.post("/unequip")
async def unequip(
    req: UnequipRequest,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> dict[str, object]:
    await unequip_weapon(db, steam_id=player.steam_id, weapon_defindex=req.weapon_defindex)
    return {"unequipped": True}


@router.post("/sell", response_model=SellResponse)
async def sell(
    req: SellRequest,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> SellResponse:
    try:
        credited, balance = await sell_skin(
            db, steam_id=player.steam_id, player_skin_id=req.player_skin_id
        )
    except SkinNotOwnedError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="you don't own that skin")
    return SellResponse(sold=True, credited=credited, balance=balance)


@router.post("/sell-all", response_model=SellAllResponse)
async def sell_all(
    req: SellAllRequest,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> SellAllResponse:
    sold, credited, balance = await sell_skins(
        db, steam_id=player.steam_id, player_skin_ids=req.player_skin_ids
    )
    return SellAllResponse(sold=sold, credited=credited, balance=balance)


@router.post("/swap", response_model=SwapResponse)
async def swap(
    req: SwapRequest,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> SwapResponse:
    try:
        result = await swap_skin(
            db,
            steam_id=player.steam_id,
            stake_player_skin_id=req.stake_player_skin_id,
            target_catalog_id=req.target_catalog_id,
            target_wear=req.target_wear,
        )
    except SkinNotOwnedError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="you don't own that skin")
    except CatalogEntryNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such target skin")
    except InvalidSwapError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    return SwapResponse(
        swapped=True,
        credited=result.credited,
        balance=result.balance,
        granted=inventory_skin(result.granted_skin, result.granted_catalog, equipped=False),
    )
