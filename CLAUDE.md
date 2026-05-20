# CLAUDE.md

Project-level guidance for Claude Code (and other AI assistants) working on
clownify. Read this before making non-trivial changes.

## What this project is

Self-hosted Leetify-style stats dashboard for a small group of friends
playing CS2 Premier. Ingest match demos via Steam Game Coordinator + Steam
Web API, parse with awpy, serve through a FastAPI + React dashboard.

## Architecture

Six docker-compose services. The three Python services share one image
(``clownify-py``) and one codebase (`backend/`); they differ only in
entrypoint.

```
   postgres             Postgres 16 (the source of truth + the job queue)

   migrate              One-shot. Runs `alembic upgrade head`, exits.
                        All other Python services depend_on this via
                        service_completed_successfully — workers never
                        start against a stale schema.

   api                  FastAPI HTTP server. NEVER does CPU work or background
                        polling. Pure async I/O on uvicorn.
                          entrypoint: uvicorn app.main:app

   ingest-worker        Steady-state Steam Web API polling, demo download,
                        match-row insert. Async (I/O-bound).
                          entrypoint: python -m app.workers.ingest_worker

   parser-worker        Claims `matches.analysis_status='pending'` via
                        SELECT ... FOR UPDATE SKIP LOCKED, runs awpy,
                        writes events + stats + highlights. CPU-bound;
                        runs in its own process so the api is never
                        blocked. Stub until chunk 5 lands.
                          entrypoint: python -m app.workers.parser_worker

   gc-bridge            Node 22 sidecar. The ONLY thing that speaks the
                        Steam Game Coordinator protocol. Exposes
                        POST /match-info and GET /health.

   frontend             Vite + React SPA. Proxies /api and /static to api
                        in dev; in prod will be served as static assets
                        by the api (deferred — production deployment is
                        out of scope of bootstrap-clownify).
```

**Why three Python services instead of one:** awpy parse takes 5–15
seconds of CPU per match. Running it in the same process as the HTTP
API would freeze the API for 5–15 seconds per match. Separate processes
fix this cleanly. The api process can guarantee fast HTTP regardless of
parse load.

**Why the Node sidecar:** the Python CS2 GC ecosystem is dead (`csgo`
PyPI package last updated 2021, pre-CS2). DoctorMcKay's
`node-globaloffensive` is the canonical, maintained CS2 GC client. We
isolate Steam protocol volatility behind one HTTP endpoint.

**Share-code chain walking** does NOT need the GC — it uses the
`GetNextMatchSharingCode` Steam Web API endpoint directly from Python
(in the ingest-worker). Only the share-code → demo URL resolution
requires the GC (and thus the Node sidecar).

**Job queue is Postgres** — we use `SELECT ... FOR UPDATE SKIP LOCKED`
on `matches.analysis_status` rather than a separate Redis/RabbitMQ. At
our scale (5 friends, ~25 matches/day) this is more than enough; Postgres
was designed for exactly this pattern.

### Code layout for the three Python services

```
backend/app/
  main.py                          api entrypoint (FastAPI app)
  workers/
    ingest_worker.py               ingest-worker entrypoint
    parser_worker.py               parser-worker entrypoint
  api/                             FastAPI routers (HTTP-side only)
  auth/                            Sign-in, sessions, crypto, dependencies
  ingest/                          Steam Web API client, gc-bridge client,
                                   downloader, poll loop body
  models/                          SQLAlchemy ORM (shared)
  schemas/                         Pydantic request/response shapes
  services/                        Cross-router business logic helpers
  db.py                            Async engine + session factory (shared)
  settings.py                      Env config (pydantic-settings, shared)
```

The api process imports from `app.api.*`. The ingest worker imports from
`app.ingest.*`. Both share `app.models`, `app.services`, `app.db`,
`app.settings`. The parser worker (when chunk 5 lands) will import
parsing logic from `app.analysis.*` (a future package).

## Spec-driven workflow

Significant changes live as OpenSpec proposals under
`openspec/changes/<change-name>/`. Each change has:

```
proposal.md   why + what + capabilities + impact
design.md     decisions, rationale, alternatives, risks
specs/<capability>/spec.md   ADDED Requirements (testable WHEN/THEN scenarios)
tasks.md      dependency-ordered, checkbox-tracked implementation list
```

The currently in-flight change is `bootstrap-clownify`. Always update
`tasks.md` checkboxes as you complete tasks. Always re-validate with
`openspec validate <change-name>` after editing specs.

## Python conventions

### Imports: absolute, always

Use `from app.X import Y`, never `from .X import Y` or `from ..X import Y`.
Relative imports are banned across the codebase. The sole exception is
the SQLAlchemy declarative base, which lives in `app/models/base.py` for
exactly this reason (to break the chicken-and-egg between
`app/models/__init__.py` and individual model files).

Example:
```python
# YES
from app.auth.crypto import encrypt
from app.models.match import Match

# NO
from ..auth.crypto import encrypt
from .match import Match
```

### Type checking: mypy must pass

mypy runs in `--strict_optional`, `--disallow-untyped-defs` mode over both
`app/` and `tests/`. The full quality gate is `make check` (docker)
or `make dev-check` (host) — both run ruff + mypy + pytest.

When adding new code, type-annotate every public function. For tests,
mypy is relaxed (`disallow_untyped_defs = false`).

For third-party libraries without stubs, add an override to
`backend/pyproject.toml` under `[[tool.mypy.overrides]]` rather than
sprinkling `# type: ignore` comments.

### Formatting: ruff

`ruff check app` for lint, `ruff format app` for formatting. Both
configured in `backend/pyproject.toml`. Line length 100, target-version
py311.

### Tests: pytest, mock external I/O

Tests live in `backend/tests/`. We use `httpx.MockTransport` for HTTP-mocking;
do not hit real Steam/Valve endpoints in unit tests. DB-backed integration
tests should use a separate test database (not yet wired up — when adding,
read the chunk-5 plan in tasks.md).

Run via `make test` (docker exec) — the host equivalent is the test
step inside `make dev-check`.

### File-layout conventions

```
backend/app/
  api/         FastAPI routers, one file per route group
  auth/        Sign-in, sessions, crypto, dependencies
  ingest/      Steam Web API client + gc-bridge HTTP client + downloader + loop
  models/      SQLAlchemy ORM (one model per file, base in base.py)
  schemas/     Pydantic request/response shapes
  services/    Cross-router business logic helpers
  db.py        Async engine + session factory
  settings.py  Env-var-driven config (pydantic-settings)
  main.py      FastAPI app + router wiring + lifespan
```

## Dev workflows

Run `make help` for the full list. The Makefile is intentionally lean:
~20 targets in two sections — Docker stack (compose-driven) and Host dev
(postgres in docker, services on host).

### Docker-compose (default)

```
make up           # postgres + migrate + api + workers + gc-bridge + frontend
make migrate      # apply pending alembic migrations
make migration name=add_X   # autogenerate a new revision
make logs-api     # tail just api logs (also logs-ingest, logs-parser, logs-gc-bridge)
make check        # ruff + mypy + pytest in the api container
make db           # psql against the dev database
make down         # stop (volumes preserved)
make clean        # stop + wipe volumes
```

### Host dev (postgres in docker, services on host)

Each Python service runs in its own terminal. Useful for IDE-attached
debugging or faster iteration.

```
# One-time:
make dev-setup                # venv + npm installs everywhere
source backend/.venv/bin/activate

# Per-session:
make dev-pg                   # postgres only (detached)
make dev-migrate              # apply alembic against localhost pg

# Each service in its own terminal:
make dev-api                  # uvicorn on host, port 8000
make dev-ingest-worker
make dev-parser-worker
make dev-frontend             # vite on host, port 5173
make dev-gc-bridge            # gc-bridge on host, port 9001

make dev-check                # ruff + mypy + pytest on host
```

### Env files (layered)

Two env files are loaded in order; later wins:

1. **`.env`** — shared values (secrets, API keys). Used by both docker-compose
   (via `env_file: .env`) and host-run dev (via pydantic-settings, resolved
   to the project root via an absolute path).
2. **`.env.local`** — optional per-machine overrides for host-run dev (e.g.
   `DATABASE_URL=postgresql+psycopg://clownify:clownify@localhost:5432/clownify`).
   Gitignored.

Docker additionally overrides DATABASE_URL / GC_BRIDGE_URL / DEMO_ARCHIVE_PATH
inline in `docker-compose.yml` so containers always use service names + container
paths regardless of what's in `.env`. Both run-modes work from the same files.

### Migrations workflow

```
# 1. Edit ORM models in backend/app/models/*.py
# 2. Autogenerate (one path — works either way you run):
make migration name=add_team_table
# 3. Review backend/alembic/versions/<rev>_*.py — autogen is NEVER perfect.
#    Add missing indexes on JSONB columns, fix server_default conversions,
#    write data migrations by hand.
# 4. Apply:
make migrate              # via docker
make dev-migrate          # via host venv
# 5. On next `make up`, the migrate service is idempotent — no-op at head.
```

For empty (data-migration) revisions, pass `--blank` to alembic directly:
`(cd backend && python -m alembic revision -m "name")`.

## Gotchas worth knowing

### CS share codes are case-sensitive

The alphabet mixes upper + lower case letters. Do NOT `.upper()` or `.lower()`
share codes anywhere — including in Pydantic validators. The canonical
57-char alphabet is `ABCDEFGHJKLMNOPQRSTUVWXYZabcdefhijkmnopqrstuvwxyz23456789`
(no `I`, no `g`, no `l`, no `0`, no `1`).

### gc-bridge no-login mode

If `STEAM_BOT_USERNAME` / `STEAM_BOT_PASSWORD` / `STEAM_BOT_SHARED_SECRET`
are missing, gc-bridge boots in "no-login" mode: `/health` still works,
`/match-info` returns 503. This lets the full stack boot for frontend /
API development without a configured throwaway Steam account.

The backend's lifespan loop similarly skips the steady-state ingest if
`STEAM_WEB_API_KEY` is missing (see `Settings.is_ingest_runnable`).

### Auth code is NOT a password

The Premier "auth code" (`AAAA-BBBBB-CCCC`) is a Valve-issued consent
token that lets us read a friend's match history. It is not a Steam
password, not a 2FA code, and grants no ability to act on Steam.
Friends grab it from Steam Support
(help.steampowered.com/en/wizard/HelpWithGame/?appid=730 → "Manage my
authentication codes"; requires Steam sign-in). That same page also
shows the friend's latest share code, so both onboarding fields are
populated from one page without launching CS2. Used to live in-game
under Watch → Your Matches → "Help me share matches with 3rd-party" —
Valve moved it to Steam Support post-CS2-launch and the in-game button
is gone.

Stored Fernet-encrypted in `player_credentials.auth_code_encrypted`.
Decrypted only inside the ingest service at point of use.

### Alembic migration UX

`make migration name=X` autogenerates a revision against the **running**
DB (via `docker compose run --no-deps api`). `make migrate` applies all
pending migrations via the dedicated `migrate` compose service.

Both rely on the live `backend/` bind-mount being present on the migrate
service. If you ever set up a new compose stack, double-check that
`migrate.volumes` includes `./backend:/app`. Without it, host-side
migration files are invisible to the container and `make migrate` will
silently no-op.

**Always review autogenerated migrations** before applying. Alembic's
autogen reliably catches column-type changes but produces false-positive
index drops for indexes declared via standalone `Index(...)` constructors
(not inside `__table_args__`). Trim those out by hand.

### awpy schema drift

awpy's per-event DataFrame attribute (e.g. `demo.kills`, `demo.footsteps`)
may **raise** (not return None/empty) when the demo lacks the
corresponding event. The parser entry point (`app/analysis/parser.py`)
catches `KeyError`/`AttributeError` and treats those as missing tables.
If a future awpy release reshapes its API in a way we don't expect, the
real-demo integration test
(`tests/integration/test_parser_real_demo.py`) is the canary — it'll
surface the breakage with a concrete demo to debug against.

#### awpy 2.x schema quirks we already accommodate

  * `grenades` is **per-tick per active grenade** (~1.5M rows in a real
    match). `parser._normalise_grenades` dedupes to one row per throw
    by filtering to `*Projectile` rows and grouping by (round, entity_id).
    All downstream consumers see the cleaned version.
  * `grenade_type` is awpy's raw class name (`CFlashbangProjectile`).
    `parser._normalise_grenade_type` maps to short tokens: `smoke`,
    `hegrenade`, `flashbang`, `molotov`, `incendiary`, `decoy`.
  * `bomb.event` values are `plant` / `defuse` / `drop` / `pickup` /
    `detonate` (NOT `planted` / `defused`).
  * Flash assists: kills have `assistedflash` (bool) + `assister_steamid`,
    not a dedicated `flash_assister_steamid` column.
  * **awpy's `Demo.flashes` property silently returns an empty DataFrame**
    even when `player_blind` events are in the demo. We bypass it by
    reading `player_blind` directly via demoparser2 (see
    `parser._read_player_blind`). Costs one extra full-file parse;
    revisit if awpy fixes upstream.
  * **Economy props are opt-in:** by default `Demo.parse()` doesn't
    extract money or equipment value. We pass
    `player_props=["current_equip_value", "round_start_equip_value",
    "balance", "armor_value"]` so the ticks DataFrame carries those.
    `round_start_equip_value` is preferred for buy-state classification
    since it's constant across each round.

### Steam GC protocol drift

The `gc-bridge` service is the most likely place to need patching as
Valve evolves the GC protocol. The Python side never sees protobufs —
all GC concerns live in `gc-bridge/src/gc-client.js`. If `match-info`
starts returning wrong fields, look there first.

## When updating this file

Add new conventions as the codebase grows. Keep examples concrete (real
file paths, real function names). Do NOT pad with general software-eng
advice; the AI already has that. Only document things specific to this
project that would surprise someone reading the code fresh.
