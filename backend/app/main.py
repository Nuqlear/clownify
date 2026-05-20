"""FastAPI HTTP entry point.

Single concern: serve HTTP. The ingest poll loop and the parser worker run
as separate processes (see ``app/workers/``) so CPU-heavy parsing never
competes with HTTP traffic.

Lifespan is currently a no-op; reserved for future per-API startup tasks
(e.g. cache warming, OpenAPI doc generation).
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import admin, auth, feed, leaderboard, match, me, onboarding, players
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
app.include_router(players.router)
app.include_router(leaderboard.router)

# Static asset mount — radar map images at /static/maps/<map>.png.
# See backend/app/static/maps/README.md for how to populate.
#
# Note: the FastAPI app does NOT serve the frontend SPA. In dev, the Vite
# dev server (port 5173) is the front door and proxies /api and /static
# back here. In production, a reverse proxy (nginx, Caddy, …) serves the
# built `frontend/dist/` directly and proxies /api and /static to the api
# process. Production deployment is out of scope of this change (D14).
_static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=_static_dir), name="static")
