"""First-time onboarding endpoint.

After a friend signs in for the first time, they're redirected to
/onboarding. The frontend posts the friend's Premier auth code and latest
share code here. We Fernet-encrypt and persist them, then mark the friend
active so the ingest service starts polling them.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.crypto import encrypt
from app.auth.dependencies import require_friend
from app.db import get_session
from app.models.credentials import PlayerCredentials
from app.models.player import Player
from app.schemas.auth import CurrentUser
from app.schemas.credentials import CredentialsPayload

router = APIRouter(prefix="/api/onboarding", tags=["onboarding"])


@router.post("", response_model=CurrentUser)
async def submit_onboarding(
    payload: CredentialsPayload,
    player: Player = Depends(require_friend),
    db: AsyncSession = Depends(get_session),
) -> CurrentUser:
    """Persist initial credentials and activate the friend."""
    now = datetime.now(timezone.utc)
    stmt = (
        pg_insert(PlayerCredentials)
        .values(
            steam_id=player.steam_id,
            auth_code_encrypted=encrypt(payload.auth_code),
            latest_share_code_encrypted=encrypt(payload.latest_share_code),
            is_active=True,
            onboarded_at=now,
            codes_updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[PlayerCredentials.steam_id],
            set_={
                "auth_code_encrypted": encrypt(payload.auth_code),
                "latest_share_code_encrypted": encrypt(payload.latest_share_code),
                "is_active": True,
                "onboarded_at": now,
                "codes_updated_at": now,
            },
        )
    )
    await db.execute(stmt)
    await db.commit()

    # Delegate the response shape to /api/me's serialiser so we never drift.
    from .me import get_me

    return await get_me(player=player, db=db)
