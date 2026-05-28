"""FastAPI HTTP entry point.

Single concern: serve HTTP. The ingest poll loop and the parser worker run
as separate processes (see ``app/workers/``) so CPU-heavy parsing never
competes with HTTP traffic.

Lifespan is currently a no-op; reserved for future per-API startup tasks
(e.g. cache warming, OpenAPI doc generation).
"""

from __future__ import annotations

import logging

from fastapi import FastAPI

from app.api import (
    admin,
    auth,
    badges,
    economy,
    feed,
    gambling,
    highlight_types,
    inhouse,
    leaderboard,
    match,
    match_votes,
    me,
    onboarding,
    players,
    records,
    skins,
    synergy,
)
from app.settings import get_settings

log = logging.getLogger(__name__)

# Touch settings at import time to fail-fast on missing env vars.
_settings = get_settings()

app = FastAPI(title="clownify", version="0.1.0")


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(onboarding.router)
app.include_router(me.router)
app.include_router(admin.router)
app.include_router(feed.router)
app.include_router(match.router)
app.include_router(match_votes.router)
app.include_router(players.router)
app.include_router(leaderboard.router)
app.include_router(records.router)
app.include_router(synergy.router)
app.include_router(highlight_types.router)
app.include_router(badges.router)
app.include_router(inhouse.router)
app.include_router(economy.router)
app.include_router(skins.router)
app.include_router(gambling.router)
