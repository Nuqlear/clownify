"""Self-service endpoints for the logged-in friend.

  GET   /api/me                 — current-user summary (authenticated only)
  PATCH /api/me/credentials     — update own auth code / latest share code
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.crypto import encrypt
from app.auth.dependencies import is_admin_steam_id, require_friend
from app.db import get_session
from app.models.credentials import PlayerCredentials
from app.models.player import Player
from app.schemas.auth import CurrentUser
from app.schemas.credentials import CredentialsPayload

router = APIRouter(prefix="/api/me", tags=["me"])


@router.get("", response_model=CurrentUser)
async def get_me(
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> CurrentUser:
    creds = await db.get(PlayerCredentials, player.steam_id)
    return CurrentUser(
        steam_id=str(player.steam_id),
        display_name=player.display_name,
        avatar_url=player.avatar_url,
        is_admin=is_admin_steam_id(player.steam_id),
        is_friend=player.is_friend,
        is_onboarded=bool(creds and creds.is_active),
        alias=player.alias,
        has_auth_code=bool(creds and creds.auth_code_encrypted),
        has_latest_share_code=bool(creds and creds.latest_share_code_encrypted),
    )


@router.patch("/credentials", response_model=CurrentUser)
async def patch_my_credentials(
    payload: CredentialsPayload,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> CurrentUser:
    """Update the friend's own Premier auth code + latest share code.

    Same payload shape as onboarding. Bumps `codes_updated_at` so the admin
    panel can show "credentials freshly rotated by player at …".
    """
    now = datetime.now(timezone.utc)
    auth_ct = encrypt(payload.auth_code)
    share_ct = encrypt(payload.latest_share_code)

    stmt = (
        pg_insert(PlayerCredentials)
        .values(
            steam_id=player.steam_id,
            auth_code_encrypted=auth_ct,
            latest_share_code_encrypted=share_ct,
            is_active=True,
            onboarded_at=now,
            codes_updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[PlayerCredentials.steam_id],
            set_={
                "auth_code_encrypted": auth_ct,
                "latest_share_code_encrypted": share_ct,
                "is_active": True,
                "codes_updated_at": now,
            },
        )
    )
    await db.execute(stmt)
    await db.commit()

    return await get_me(player=player, db=db)
