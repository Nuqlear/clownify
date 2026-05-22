# CLAUDE.md

Project-level guidance for Claude Code working on clownify. Read this
before making non-trivial changes.

## What this project is

Self-hosted Leetify-style stats dashboard for a small group of friends
playing CS2 Premier. Ingests match demos via Steam Game Coordinator +
Steam Web API, parses with awpy, serves through a FastAPI + React
dashboard.

## Architecture

Eight workloads on a local k3d cluster, driven by Tilt. The four Python
workloads share one image (`clownify-py`) and one codebase (`backend/`);
they differ only in `command:` override on the Pod spec.

| workload      | k8s kind            | role |
| ------------- | ------------------- | ---- |
| postgres      | Deployment + PVC    | Source of truth + job queue (`FOR UPDATE SKIP LOCKED` on `matches.analysis_status`) |
| migrate       | Job                 | One-shot `alembic upgrade head`. Other Deployments wait for it via Tilt `resource_deps`. |
| api           | Deployment          | FastAPI on uvicorn. Async I/O only — never CPU work or background polling. |
| ingest-worker | Deployment          | Polls Steam Web API, downloads demos, inserts match rows. |
| parser-worker | Deployment ×3       | Claims pending matches, runs awpy, writes events/stats. CPU-bound. |
| seaweedfs     | Deployment + PVC    | S3-compatible blob store for demo archives. |
| gc-bridge     | Deployment          | Node sidecar. The ONLY thing speaking the Steam GC protocol. `POST /match-info`, `GET /health`. |
| frontend      | Deployment          | Vite + React SPA (dev server). |

All Services are `ClusterIP`; host access is via Tilt port-forwards. Every
workload runs under a dedicated ServiceAccount (`clownify-<workload>`) —
no Roles are bound yet, but the SAs are the RBAC scaffolding future work
hangs permissions off of.

**Three Python services, not one:** awpy parse is 5–15s CPU per match;
in-process would freeze the API. Separate processes give the api hard
fast-HTTP guarantees regardless of parse load.

**Node sidecar:** the Python CS2 GC ecosystem is dead (`csgo` pypi last
touched 2021, pre-CS2). DoctorMcKay's `node-globaloffensive` is the
maintained client. We isolate Steam protocol volatility behind one HTTP
endpoint. Share-code chain walking is plain Steam Web API (Python);
only share-code → demo URL needs the GC.

### Backend code layout

```
backend/app/
  main.py        api entrypoint (FastAPI app + router wiring + lifespan)
  workers/       ingest_worker.py + parser_worker.py entrypoints
  api/           FastAPI routers, one file per route group
  auth/          Sign-in, sessions, crypto, dependencies
  ingest/        Steam Web API + gc-bridge client + downloader + poll loop
  models/        SQLAlchemy ORM (one file per model; base in base.py)
  schemas/       Pydantic request/response shapes
  services/      Cross-router business logic
  db.py          Async engine + session factory
  settings.py    Env config (pydantic-settings)
```

Parser logic (future, post-chunk-5) will live in `app.analysis.*`.

### Dev manifest layout

```
dev/k8s/
  namespace.yaml         clownify namespace
  postgres.yaml          Deployment + Service + PVC + ServiceAccount
  seaweedfs.yaml         Deployment + Service + PVC + ConfigMap + ServiceAccount
  api.yaml               Deployment + Service + ServiceAccount
  ingest-worker.yaml     Deployment + ServiceAccount
  parser-worker.yaml     Deployment (3 replicas) + ServiceAccount
  migrate.yaml           Job + ServiceAccount
  gc-bridge.yaml         Deployment + Service + ServiceAccount
  frontend.yaml          Deployment + Service + ServiceAccount
Tiltfile                 image builds, live_update sync rules, port_forwards, resource_deps
scripts/cluster-up.sh    idempotent k3d cluster create (UDP 27015 pre-mapped)
scripts/check-dev-prereqs.sh   tool/version checks (used by `make prereqs`)
```

Flat layout, no kustomize, no overlays — production manifests live in a
separate repo. The cluster-DNS overrides (`DATABASE_URL`, `GC_BRIDGE_URL`,
`S3_ENDPOINT_URL`) are set inline on each Deployment; the rest of `.env`
flows in via the Tilt-regenerated `clownify-env` Secret.

## Spec-driven workflow

Significant changes live as OpenSpec proposals under
`openspec/changes/<change-name>/`:

- `proposal.md` — why + what + impact
- `design.md` — decisions, alternatives, risks
- `specs/<capability>/spec.md` — testable WHEN/THEN scenarios
- `tasks.md` — dependency-ordered checkbox list

Currently in-flight: `bootstrap-clownify`. Update task checkboxes as you
go; re-validate with `openspec validate <change-name>` after editing
specs.

## Python conventions

**Imports: absolute, always.** `from app.X import Y`, never relative.
The sole exception is `app/models/base.py`, which exists to break the
circular import between `app/models/__init__.py` and individual model
files.

**Type checking: mypy must pass.** `--strict_optional` and
`--disallow-untyped-defs` over `app/` and `tests/`. Type-annotate every
public function. For libraries without stubs, add an override under
`[[tool.mypy.overrides]]` in `backend/pyproject.toml` rather than
sprinkling `# type: ignore`.

**Formatting: ruff.** `ruff check app`, `ruff format app`. Line length
100, py311.

**Tests: pytest, mock external I/O.** Tests live in `backend/tests/`.
Use `httpx.MockTransport` — never hit real Steam/Valve in unit tests.
DB-backed integration tests should use a separate test database (not
yet wired).

Full quality gate: `make check`. Quick test loop:
`kubectl exec -n clownify deploy/api -- pytest -v`.

## Frontend conventions

**Tables must be sortable by clicking on column headers.** Every data table
in the UI follows the same interaction: click a header to sort by that
column, click again to flip direction. The active column shows a `▲` / `▼`
arrow next to the label. Do not invent separate sort UIs (tab strips, sort
dropdowns, etc.) — header clicks are the convention. The `MatchDetail/Kills`
tab is the reference implementation.

**Player and round filters reuse shared components.** The trigger-button +
popover pattern lives in `components/PlayerMultiSelect.jsx` (generic
player picker) and `components/RoundFilter.jsx` (round multi-select).
`FriendFilter` is the global-friends wrapper around `PlayerMultiSelect`.
Don't roll bespoke chip rows for these — use the shared component so
filtering looks the same across every page.

**Weapon glyphs come from `/icons/weapons/*.svg`** (Valve's panorama assets
extracted via Juknum/counter-strike-icons, rewritten to
`fill="currentColor"`). Render via the `WeaponIcon` component, which uses
CSS `mask-image` so the silhouette tints with the surrounding text color.
Deathnotice tags (HS, no-scope, penetrate, smoke-kill) live in
`/icons/tags/` and render via `TagIcon`. Both components handle the awpy →
Valve slug aliasing (e.g. `m4a4` → `m4a1.svg`) — don't hard-code asset
paths in components.

## gc-bridge conventions

- **Runs in k8s on `node:22-bookworm-slim`.** `engines.node` is `>=22`.
  `gc-bridge/.nvmrc` (24.11) is a hint for occasional host runs.
- **`src/app.js` vs `src/server.js`.** `app.js` exports
  `createApp({ gc, log })` — pure express wiring, no env reads, no
  `listen()`. `server.js` is the process entry: loads `.env` via
  `dotenv`, builds the GC client (or runs no-login), mounts the app,
  listens. Tests import `createApp` directly and stub `gc`.
- **Tests in `gc-bridge/test/`** — Node's built-in test runner
  (`node --test`). Run via `make check` or
  `kubectl exec -n clownify deploy/gc-bridge -- npm test`. Tilt syncs
  the whole `gc-bridge/src` into the Pod so tests stay visible against
  the latest source.
- **2FA via `steam-totp`.** `SteamUser.generateAuthCode()` was removed
  in steam-user v5.

## Dev workflows

Single mode: k3d + Tilt. The k3d cluster is one-time bootstrap via
`make cluster` (idempotent). `make up` brings the stack online with hot
reload wired up by Tilt's `live_update` rules; the Tilt UI streams every
Pod's logs at <http://localhost:10350>. For IDE LSP / type-checking,
create a venv under `backend/.venv` purely for editor integration (see
README).

```
make prereqs               # verify k3d / kubectl / tilt / docker / jq versions
make cluster               # create the local k3d cluster (one-time; idempotent)
make up                    # boot the stack (auto-runs make cluster first)
make logs [s=<svc>]        # all logs, or one service
make migrate               # re-run the migrate Job (tilt trigger migrate)
make migration name=add_X  # autogenerate a revision inside the api Pod, copy back to host
make check                 # ruff + mypy + pytest in api Pod + gc-bridge tests
make db                    # kubectl exec into the postgres Pod
make seed [CFG=...]        # kubectl cp scripts/ into api Pod, exec the seed script
make maps                  # exec awpy in api Pod, kubectl cp radar PNGs back to frontend/public/maps/
make down                  # tilt down — Pods stop, PVCs survive
make clean                 # confirms, then deletes the k3d cluster + all PVCs
make cluster-delete        # delete the k3d cluster (no confirmation)
```

`.env` at the repo root is the only env file. Tilt regenerates the
`clownify-env` Secret from it on every run (`kubectl create secret
--from-env-file=.env --dry-run=client -o yaml | kubectl apply`); every
Deployment loads env via `envFrom: secretRef: clownify-env`. The three
service-discovery overrides (`DATABASE_URL`, `GC_BRIDGE_URL`,
`S3_ENDPOINT_URL`) are set as per-Deployment env on the manifests so
they win over `.env` defaults and resolve to cluster DNS (`postgres.
clownify.svc.cluster.local`, etc.).

For empty (data-only) migrations:
`kubectl exec -n clownify deploy/api -- alembic revision -m "name"`
(then `kubectl cp` the new file out, like `make migration` does).

## Gotchas worth knowing

**Workers don't hot-reload.** `ingest-worker` and `parser-worker` are
long-running Python processes (no uvicorn `--reload` like the api), and
they share the `clownify-py` image with api/migrate — which means we
can't bake a per-process restart supervisor (`restart_process`) into the
image without conflicting with the other workloads' `command:`
overrides. Tilt's sync ships your edited file into all four Pods, but
only api's uvicorn picks it up. For workers: trigger the rollout
explicitly via `tilt trigger parser-worker` / `tilt trigger ingest-worker`
in the Tilt UI, or `kubectl --context=k3d-clownify rollout restart
deploy/parser-worker deploy/ingest-worker -n clownify` from the shell.
Symptom of forgetting: rows get re-written but the new column data is
JSON null instead of populated.

**UDP ports require cluster-recreate.** k3d only honors port mappings
declared at `k3d cluster create` time. The only UDP port we pre-map is
27015 (forward-looking for the cs2-server in `add-inhouse-league`). If a
future change needs another UDP port, you must
`make clean && make cluster` to recreate the cluster with the new
mapping; you cannot add the mapping in-place. TCP ports go through Tilt
`port_forwards` and don't have this constraint.

**`make cluster` does NOT touch your active kubectl context.** k3d's
auto-switch is suppressed via `--kubeconfig-switch-context=false` in
`scripts/cluster-up.sh`; the context entry is still merged into
`~/.kube/config` as `k3d-clownify`, but ad-hoc `kubectl` (outside the
Make targets) keeps targeting whatever you were on before. To query the
dev cluster directly, use `kubectl --context=k3d-clownify ...`. The
Makefile pins `kubectl --context=k3d-clownify` and feeds tilt a localized
`KUBECONFIG` (via `k3d kubeconfig write`), so Make targets work
regardless of the user's active context.

**Postgres data lives in a PVC; only `make clean` wipes it.** `make down`
(`tilt down`) deletes Pods but leaves the `postgres-data-pvc` and
`seaweedfs-data-pvc` intact, so subsequent `make up` boots against the
same data. `make clean` deletes the k3d cluster entirely, which deletes
the PVCs along with it — that is the only path that loses dev data. Run
`make seed` after a `make clean` cycle.

**Team-identity scores vs side scores.** `matches.final_score_t` and
`final_score_ct` are *T-side* and *CT-side* totals — sums of all rounds
won by whoever was wearing that side, mixed across both halves. The
in-game scoreboard shows team-identity scores (the same team keeps its
score across the side swap at halftime). Compute team-identity scores
client-side via `lib/teams.js::computeTeamScores` rather than displaying
`final_score_t` / `_ct` directly.

**CS share codes are case-sensitive.** The alphabet mixes upper + lower.
Do NOT `.upper()` or `.lower()` share codes anywhere — including in
Pydantic validators. Canonical alphabet:
`ABCDEFGHJKLMNOPQRSTUVWXYZabcdefhijkmnopqrstuvwxyz23456789` (no `I`,
`g`, `l`, `0`, `1`).

**gc-bridge no-login mode.** If `STEAM_BOT_USERNAME` /
`STEAM_BOT_PASSWORD` / `STEAM_BOT_SHARED_SECRET` are missing, gc-bridge
boots with `/health` working and `/match-info` returning 503. The
backend's lifespan loop similarly skips steady-state ingest if
`STEAM_WEB_API_KEY` is missing (see `Settings.is_ingest_runnable`).

**Autogen migrations are never perfect.** Always review
`backend/alembic/versions/<rev>_*.py` before applying — autogen misses
index drops for standalone `Index(...)` constructors (not inside
`__table_args__`) and JSONB indexes.

**Steam GC protocol drift.** gc-bridge is the most likely place to need
patching as Valve evolves the protocol. All GC concerns live in
`gc-bridge/src/gc-client.js`. If `match-info` returns wrong fields,
look there first.

**Premier vs Competitive can only be told from the demo.** The GC's
`reservation.game_type` bitfield uses `0x008` for *all* ranked 5v5
matches; `reservation.rankings[]` comes back empty for matches the bot
wasn't a participant in. So gc-bridge returns `match_type=null` for
ranked 5v5 and `"wingman"` only when bit `0x002` is set. The parser
refines `match_type` to `"premier" / "competitive"` by reading
`CCSPlayerController.m_iCompetitiveRankType` from one tick (`11`=Premier,
`12`=Competitive, `7`=Wingman); see `app.analysis.parser.read_match_type`.
If `INGEST_PREMIER_ONLY=True`, non-Premier matches end up as
`download_status='cancelled' / analysis_status='cancelled'` with the demo
deleted from S3.

**Match lifecycle.** `ingest-worker` chain-walks Steam Web API. The
initial status of new rows depends on `player_credentials.onboarding_walked`:

  * **First poll** (`onboarding_walked=False`): every discovered match
    is recorded as `download='skipped' / analysis='skipped'`. Metadata
    (share code, match_type from gc-bridge, played_at) is captured but
    no demo is fetched. When the chain naturally exhausts, the flag
    flips to True. Admin promotes individual skipped rows to `queued`
    via `POST /api/admin/matches/{id}/parse` for selective backfill.
  * **Steady state** (`True`): every new match queues as
    `download='queued' / analysis='pending'` for parser-worker to drain.

`parser-worker` owns everything downstream via a single claim loop with
two job kinds:

  * `download` — picks up `download='queued'`, re-resolves the demo URL
    via gc-bridge, fetches to S3, flips to `download='complete' /
    analysis='pending'`.
  * `parse` — picks up `download='complete' AND analysis='pending'`,
    stages the demo, reads `m_iCompetitiveRankType` (one tick), then
    either runs the full awpy parse or cancels and deletes the demo.

The two job types share one `FOR UPDATE SKIP LOCKED` claim path so the
three parser-worker replicas interleave downloads and parses naturally.
`cancelled` is the terminal state for "rejected by `INGEST_PREMIER_ONLY`";
`skipped` means "discovered during onboarding, never downloaded — admin
can promote to `queued` to backfill."

### awpy schema drift

awpy's per-event DataFrame attribute (`demo.kills`, `demo.footsteps`)
may **raise** (not return None/empty) when the demo lacks the event.
`app/analysis/parser.py` catches `KeyError`/`AttributeError` and treats
those as missing tables. The real-demo integration test
(`tests/integration/test_parser_real_demo.py`) is the canary for API
reshapes.

awpy 2.x quirks already accommodated:

- `grenades` is per-tick per active grenade (~1.5M rows / match).
  `parser._normalise_grenades` dedupes to one row per throw.
- `grenade_type` is awpy's raw class name (`CFlashbangProjectile`);
  `parser._normalise_grenade_type` maps to `smoke` / `hegrenade` /
  `flashbang` / `molotov` / `incendiary` / `decoy`.
- `bomb.event` values: `plant` / `defuse` / `drop` / `pickup` /
  `detonate` (NOT `planted` / `defused`).
- Flash assists: kills have `assistedflash` (bool) + `assister_steamid`,
  not a separate `flash_assister_steamid` column.
- `Demo.flashes` silently returns empty even when `player_blind` events
  exist. `parser._read_player_blind` bypasses via demoparser2 (one
  extra full-file parse; revisit if awpy fixes upstream).
- Economy props are opt-in. We pass `player_props=["current_equip_value",
  "round_start_equip_value", "balance", "armor_value"]` so the ticks
  DataFrame carries them. Use `round_start_equip_value` for buy-state
  classification (constant across the round).
