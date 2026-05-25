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
    database_url: str = Field(
        default="postgresql+psycopg://clownify:clownify@postgres:5432/clownify"
    )

    # Break-glass bootstrap admin (optional). Admins are DB-backed
    # (`players.is_admin`) and managed through the UI; this single SteamID is
    # always treated as admin and self-healed to `is_admin=True` on login, so
    # you can never lock yourself out of the admin list. Leave empty to rely
    # solely on the database.
    admin_steamid: str = ""
    # Steam Web API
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

    # --- Inhouse league: cs2-server lifecycle + matchzy + ELO ---
    # In-cluster base URL of the api Service. Used to build the URLs we hand
    # to matchzy: the `matchzy_loadmatch_url` config-fetch endpoint and the
    # event/demo webhook callbacks stamped into the config payload. cs2-server
    # resolves this name from inside the pod network, so it MUST be the
    # in-cluster Service DNS — never the public ingress (matchzy would
    # otherwise re-enter via cluster ingress + TLS for every request).
    # Default targets dev's `api` Service in the clownify namespace; the
    # prod deploy overrides it because there the Service is `clownify-api`.
    api_internal_base_url: str = "http://api.clownify.svc.cluster.local:8000"
    # The kubernetes namespace that hosts the cs2-server Deployment (lives
    # alongside api/parser-worker/etc).
    cs2_namespace: str = "clownify"
    # Name of the cs2-server Deployment patched 0↔1 on lobby create/teardown.
    cs2_deployment_name: str = "cs2-server"
    # In-cluster Service DNS for the RCON TCP port.
    cs2_rcon_service_host: str = "cs2-server-rcon.clownify.svc.cluster.local"
    cs2_rcon_port: int = 27015
    cs2_rcon_password: str = ""
    # Externally reachable host friends connect to (e.g. the host IP for
    # k3d-via-klipper-lb). Stamped into the lobby connect string. This is
    # the default endpoint in the UI selector.
    cs2_public_host: str = ""
    # Label shown for the default endpoint (``cs2_public_host``) in the UI
    # selector.
    cs2_public_host_label: str = "auto"
    # Optional comma-separated list of additional hosts offered as
    # alternative connect endpoints in the lobby UI (e.g. region-specific
    # domains). Each entry is ``Label=host``; a bare ``host`` uses the host
    # as its own label. Same ``cs2_game_port`` is assumed for all.
    cs2_public_hosts_extra: str = ""
    cs2_game_port: int = 27015
    # Time we wait for the cs2-server Pod + matchzy to become healthy after
    # scaling up before giving up and tearing down. Generous default
    # because a cold-PVC first launch runs SteamCMD (~30 GB game install)
    # before matchzy answers RCON; the partial-PVC retry inside the
    # entrypoint can chew another minute or two.
    cs2_start_timeout_seconds: int = 1800

    # --- Inhouse launch worker (lease + reclaim, see workers/inhouse_worker.py) ---
    # How often the worker polls for queued / abandoned launches.
    inhouse_launch_poll_interval_seconds: int = 5
    # A claim is reclaimable by another worker once now() - claimed_at
    # exceeds this. Must be > heartbeat interval by a healthy margin so
    # brief stalls (DB blip, GC pause) don't trigger spurious reclaim.
    inhouse_launch_lease_ttl_seconds: int = 300
    # How often the worker refreshes claimed_at while a launch is in
    # flight. Heartbeat << lease_ttl.
    inhouse_launch_heartbeat_interval_seconds: int = 30
    # Maximum number of claim attempts before a launch is dead-lettered
    # (launch_status='failed', no further reclaim). Admin must cancel.
    inhouse_launch_max_attempts: int = 3

    # HMAC secret for the matchzy → backend webhooks (events + demo upload).
    matchzy_webhook_secret: str = ""
    # HMAC secret for the per-lobby matchzy_loadmatch_url config-fetch token.
    # Deliberately separate from matchzy_webhook_secret per design D5 so a
    # compromise of one doesn't escalate.
    matchzy_config_auth_secret: str = ""
    matchzy_config_auth_ttl_seconds: int = 900

    # ELO knobs (design D8).
    inhouse_elo_k_factor: int = 32
    inhouse_elo_base_rating: int = 1000

    # Clown / MVP award thresholds. A category crowns a winner only when at
    # least ``min_total_votes`` votes are cast for it (a per-game quorum) AND
    # the most-voted player has at least ``min_winner_votes`` (so a 1-1-1
    # split crowns nobody). For testing, set both to 1 in .env
    # (INHOUSE_AWARD_MIN_TOTAL_VOTES=1 / INHOUSE_AWARD_MIN_WINNER_VOTES=1) so a
    # single vote is enough.
    inhouse_award_min_total_votes: int = 3
    inhouse_award_min_winner_votes: int = 2
    inhouse_map_pool: list[str] = Field(
        default_factory=lambda: [
            "de_mirage",
            "de_inferno",
            "de_anubis",
            "de_nuke",
            "de_ancient",
            "de_dust2",
            "de_overpass",
        ]
    )

    @property
    def is_ingest_runnable(self) -> bool:
        """Ingest loop will run only if a Steam Web API key is configured.

        Per-friend Steam Guard secrets etc. live in the gc-bridge service —
        the Python side only needs the Web API key to do chain walking.
        """
        return bool(self.ingest_enabled and self.steam_web_api_key)

    @property
    def is_inhouse_runnable(self) -> bool:
        """Inhouse league UI affordances are enabled only when every required
        secret/host is configured.

        Gates the ``/api/inhouse/status`` ``is_inhouse_runnable`` flag the
        frontend uses to disable the "New lobby" entry-point with a
        tooltip when the deployment isn't fully wired (e.g. a fresh dev
        box without RCON/webhook secrets in ``.env``).
        """
        return bool(
            self.cs2_rcon_password
            and self.matchzy_webhook_secret
            and self.matchzy_config_auth_secret
            and self.cs2_public_host
            and self.cs2_deployment_name
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
