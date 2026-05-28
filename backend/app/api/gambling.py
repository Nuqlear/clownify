"""Gambling endpoints — cases + upgrades. All act on the calling player.

  GET  /api/skins/cases               — list cases + drop tables
  POST /api/skins/cases/:key/open     — spend balance, open a case
  GET  /api/skins/upgrade/odds        — preview an upgrade's success chance
  POST /api/skins/upgrade             — stake a skin + fee to upgrade

Insufficient balance → 402; ownership / eligibility problems → 404 / 400.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.skins import catalog_entry, inventory_skin
from app.auth.dependencies import require_friend
from app.db import get_session
from app.models.player import Player
from app.schemas.skins import (
    CaseItemOut,
    CaseOpenResponse,
    CaseOut,
    UpgradeOddsOut,
    UpgradeRequest,
    UpgradeResponse,
)
from app.services.balance_service import InsufficientFundsError
from app.services.gambling_service import (
    CaseNotFoundError,
    EmptyCaseError,
    InvalidUpgradeError,
    get_upgrade_odds,
    list_cases,
    open_case,
    upgrade_skin,
)
from app.services.skins_service import CatalogEntryNotFoundError, SkinNotOwnedError

router = APIRouter(prefix="/api/skins", tags=["skins"])

_INSUFFICIENT = status.HTTP_402_PAYMENT_REQUIRED


@router.get("/cases", response_model=list[CaseOut])
async def get_cases(
    _: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> list[CaseOut]:
    cases = await list_cases(db)
    return [
        CaseOut(
            key=case.key,
            name=case.name,
            price=case.price,
            image_url=case.image_url,
            items=[CaseItemOut(catalog=catalog_entry(cat), weight=w) for cat, w in items],
        )
        for case, items in cases
    ]


@router.post("/cases/{case_key}/open", response_model=CaseOpenResponse)
async def post_open_case(
    case_key: str,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> CaseOpenResponse:
    try:
        result = await open_case(db, steam_id=player.steam_id, case_key=case_key)
    except CaseNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such case")
    except EmptyCaseError:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="case has no items")
    except InsufficientFundsError:
        raise HTTPException(status_code=_INSUFFICIENT, detail="not enough balance")
    return CaseOpenResponse(
        skin=inventory_skin(result.skin, result.catalog, equipped=False),
        cost=result.cost,
        balance=result.balance,
    )


@router.get("/upgrade/odds", response_model=UpgradeOddsOut)
async def upgrade_odds(
    stake_player_skin_id: int = Query(...),
    target_catalog_id: int = Query(...),
    target_wear: str | None = Query(default=None),
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> UpgradeOddsOut:
    try:
        stake_price, target_price, prob = await get_upgrade_odds(
            db,
            steam_id=player.steam_id,
            stake_player_skin_id=stake_player_skin_id,
            target_catalog_id=target_catalog_id,
            target_wear=target_wear,
        )
    except SkinNotOwnedError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="you don't own that skin")
    except CatalogEntryNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such target skin")
    except InvalidUpgradeError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    multiplier = round(target_price / stake_price, 2) if stake_price else 0.0
    return UpgradeOddsOut(
        stake_price=stake_price,
        target_price=target_price,
        multiplier=multiplier,
        probability=prob,
    )


@router.post("/upgrade", response_model=UpgradeResponse)
async def post_upgrade(
    req: UpgradeRequest,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> UpgradeResponse:
    try:
        result = await upgrade_skin(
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
    except InvalidUpgradeError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except InsufficientFundsError:
        raise HTTPException(status_code=_INSUFFICIENT, detail="not enough balance")
    return UpgradeResponse(
        succeeded=result.succeeded,
        probability=result.probability,
        roll=result.roll,
        balance=result.balance,
        granted=(
            inventory_skin(result.granted_skin, result.granted_catalog, equipped=False)
            if result.granted_skin is not None and result.granted_catalog is not None
            else None
        ),
    )
