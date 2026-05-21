"""Application configuration loaded from environment variables.

We use pydantic-settings so each setting is typed, documented, and validated at
process startup. Failing fast at startup if a required secret is missing beats
hitting a NoneType at the moment we try to use it.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# The project's env files live at the repo root (sibling to `backend/`).
# We resolve absolute paths so they're found regardless of CWD — both
# `make dev-api` (CWD=backend/) and any `python -m uvicorn …` work.
#
# Layered loading: `.env` is the shared/default file (checked-in template
# in `.env.example`, gitignored once filled in). `.env.local` is an
# optional per-machine override (also gitignored). Pydantic-settings
# applies them in order, so `.env.local` wins for any key it defines.
#
# Inside the docker-compose stack these absolute paths point at the host
# filesystem, which is invisible from inside the container; that's
# harmless because docker-compose's `env_file: .env` + `environment:`
# block already injects the right values into os.environ, and
# pydantic-settings prefers env vars over .env files.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILES = (
    str(_PROJECT_ROOT / ".env"),
    str(_PROJECT_ROOT / ".env.local"),
)


class Settings(BaseSettings):
    """Concrete env-backed configuration.

    Required secrets (no defaults) cause startup to fail when missing — see the
    auth-and-friends and match-ingest specs for the explicit fail-fast scenarios.
    """

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Public URL the app is reachable at (used to construct OpenID return URL)
    app_base_url: str = Field(default="http://localhost:5173")

    # Database
    database_url: str = Field(default="postgresql+psycopg://clownify:clownify@postgres:5432/clownify")

    # Admin & Steam Web API
    admin_steamid: str
    steam_web_api_key: str

    # Throwaway Steam bot credentials for GC polling
    steam_bot_username: str
    steam_bot_password: str
    steam_bot_shared_secret: str

    # Fernet key source (raw Fernet key, base64-urlsafe-encoded 32 bytes)
    secret_key: str

    # Steady-state poll interval, in seconds
    match_fetch_interval_seconds: int = 300

    # S3-compatible object storage for demo archive (SeaweedFS in dev).
    s3_endpoint_url: str = "http://seaweedfs:8333"
    s3_access_key: str = "clownifydevkey"
    s3_secret_key: str = "clownifydevsecret0123456789abcdef"
    s3_bucket: str = "clownify-demos"
    s3_region: str = "us-east-1"

    # Base URL of the gc-bridge Node sidecar (the only piece that talks to
    # the Steam Game Coordinator). Defaults to the docker-compose service.
    gc_bridge_url: str = "http://gc-bridge:9001"

    # If False, the steady-state poll loop does not run. Useful for UI/API
    # development without a throwaway Steam account.
    ingest_enabled: bool = True

    # If True, the pipeline keeps only Premier matches. Wingman is dropped
    # at the gc-bridge gate (no DB row). Standard Competitive is detected
    # post-download in parser-worker (via CCSPlayerController.
    # m_iCompetitiveRankType in the demo) and rejected as
    # download_status='cancelled' / analysis_status='cancelled' with the
    # demo deleted from S3. The GC cannot distinguish Premier from
    # Competitive for non-participant matches, so this check has to happen
    # after download — no pre-download signal exists.
    ingest_premier_only: bool = True

    # Badges aggregate over the last N matches a player has played, not their
    # entire history — so the badge row tracks current form. `badge_min_matches`
    # is the global eligibility floor (no badges below it).
    badge_match_window: int = 30
    badge_min_matches: int = 2

    @property
    def is_ingest_runnable(self) -> bool:
        """Ingest loop will run only if a Steam Web API key is configured.

        Per-friend Steam Guard secrets etc. live in the gc-bridge service —
        the Python side only needs the Web API key to do chain walking.
        """
        return bool(self.ingest_enabled and self.steam_web_api_key)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
