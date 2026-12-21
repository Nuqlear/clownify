# Working on clownify

clownify tracks CS2 Premier matches and runs private 5v5 leagues. Both
paths feed the same demo parser and React dashboard.

Start with the [README](README.md) for setup, player onboarding, and lobby
testing. Use `make help` for the current command list.

## Before changing code

- For significant changes, check `openspec/changes/` for the relevant
  proposal, design, capability specs, and tasks. Keep `tasks.md` current
  and run `openspec validate <change-name>` after editing specs.
- Check [Tiltfile](Tiltfile) for build, sync, and startup behavior and
  [dev/k8s](dev/k8s) for workload commands, permissions, and storage.
- Use `make up` to create the k3d cluster and start Tilt. Make leaves
  your active kubectl context unchanged. Always target the dev cluster
  explicitly for manual commands.

```sh
kubectl --context=k3d-clownify -n clownify get pods
make logs s=api
```

Tilt loads `.env` into the `clownify-env` Secret. Inline manifest values
override the database, bridge, and object storage URLs. Keep host-only
overrides and production backup credentials in `.env.local`.

Vite and Uvicorn reload synced code. Tilt restarts the Node bridge on
source changes. Python workers keep running the code they imported at
startup. After worker edits, rebuild the affected resource in Tilt and
check its logs before testing. After changing `.env`, wait for the Secret
update and restart the affected deployments.

**Protect local data.** `make down` keeps persistent volumes. `make clean`
and `make cluster-delete` delete them, and the latter skips confirmation.
`make seed-from-prod` drops and recreates the dev database. Use `make seed`
for ordinary roster setup.

## Verification

| Change | Check |
| --- | --- |
| Backend | `make check` runs Ruff, mypy, and pytest in the API pod. |
| Focused backend test | `kubectl --context=k3d-clownify -n clownify exec deploy/api -- pytest -q tests/test_balance.py` |
| Steam bridge | With Node 22+ and dependencies installed, run `npm --prefix gc-bridge test` on the host. |
| Frontend | Run `npm --prefix frontend run build` and exercise the changed view in the browser. |
| CS2 image or plugins | Run `make inhouse-image` with Tilt running, then follow “Test solo with bots” in the [README](README.md#inhouse-league). |

**Check the bridge test count.** `make check` also invokes `npm test` in
the bridge pod. The [Dockerfile](gc-bridge/Dockerfile) copies only `src/`
and Tilt syncs only that directory. The command can succeed with zero tests.

- Mock Steam and other external I/O in unit tests. Use `httpx.MockTransport`
  for Python clients. Bridge tests import `createApp` from `gc-bridge/src/app.js`
  and inject a stub GC client. Keep login and listening in `src/server.js`.
- Pytest defaults to `clownify_test`. Integration fixtures create the test
  database and truncate tables between tests. Keep it separate from dev.
- The [real-demo test](backend/tests/integration/test_parser_real_demo.py)
  skips without [a sample demo](backend/tests/fixtures/README.md).
  `backend/.dockerignore` excludes demos. For an in-pod run, copy the
  fixture to `/app/tests/fixtures/sample.dem` in the API pod first.

## Backend conventions

Backend module paths below are relative to `backend/app/`.

- Use Python 3.11, absolute `from app... import ...` imports, and typed
  functions. Ruff uses 100 columns. Check [pyproject.toml](backend/pyproject.toml)
  for mypy overrides before adding ignores for untyped dependencies.
- Keep FastAPI handlers in `api/`, schemas in `schemas/`, SQLAlchemy models
  in `models/`, and shared business logic in `services/`. Keep CPU-heavy
  parsing and long-running polling out of the API process.
- Generate migrations with a descriptive name, e.g. `make migration name=add_team_table`. Review the
  revision in [backend/alembic/versions](backend/alembic/versions) for
  missing index changes, especially standalone and JSONB indexes, before
  running `make migrate`.
- Use `require_admin` and `player_is_admin` in `auth/dependencies.py`.
  `ADMIN_STEAMID` grants bootstrap access alongside `players.is_admin`.
  Admins must be friends. Keep the guard against removing the last admin.
- Preserve the exact case of Steam share codes. `SECRET_KEY` encrypts
  player credentials. Changing it requires re-encrypting existing rows.

## Premier match flow

1. `workers/ingest_worker.py` polls the Steam Web API. In `ingest/resolver.py`,
   the initial history walk records matches as `skipped` for optional admin
   backfill. Set `onboarding_walked` only after the chain ends. Later polls
   queue new matches for download.
2. [gc-bridge](gc-bridge/src/gc-client.js) owns the Steam Game Coordinator
   protocol and resolves share codes to demo URLs. Without bot credentials,
   `/health` still works and `/match-info` returns 503. Without a Web API key,
   the ingest worker idles.
3. `workers/parser_worker.py` claims both download and parse jobs via
   `FOR UPDATE SKIP LOCKED`. It downloads demos to SeaweedFS via S3 and
   parses staged files. Preserve the claim and stale-job recovery logic
   when changing job states. Multiple replicas share this queue.

The bridge can identify Wingman, but ranked 5v5 needs the demo's rank type.
With `INGEST_PREMIER_ONLY`, ingest drops known Wingman matches before insert.
The parser uses `analysis/parsing/premier.py` to reject non-Premier demos,
mark them `cancelled`, and remove the demo. A failed probe returning `None`
falls through to the full parse. Inhouse matches bypass this probe.

### Parser pitfalls

- Keep awpy compatibility handling in `analysis/parsing/awpy_loader.py`.
  Missing event tables can raise on access. A demo with no grenades can
  yield a frame with no columns.
- Use raw `player_blind` events for flashes and `weapon_fire` for per-player
  grenade counts in `analysis/stats/utility.py`. Reconnects can break thrower
  attribution in awpy's grenade data. Use that data for trajectories.
- Use `round_start_equip_value` for buy classification. Equipment changes
  during a round.

## Inhouse match flow

1. `services/inhouse_service.py` creates a pending lobby and queues its
   launch. Partial unique indexes allow one active season and one pending
   or live lobby. Preserve the 409 response on concurrent lobby creation.
2. `inhouse/balance.py` supports Elo and a composite of Elo and inhouse
   HLTV rating. Direct map selection completes immediately. Vote and veto
   lobbies can have a null map until selection finishes.
3. `workers/inhouse_worker.py` claims only pending lobbies with completed
   map selection. It scales up `cs2-server`, waits for readiness, and sends
   signed config URLs over RCON. Keep blocking calls off the event loop so
   the launch lease heartbeat and cancellation checks can run.
4. MatchZy posts events and raw demo bytes to `api/inhouse.py`. The API
   stops the server after both `series_end` and demo upload, or on admin
   cancellation. The API and inhouse worker share the namespace-scoped
   [scaler role](dev/k8s/cs2-server.yaml). This flow bypasses gc-bridge.
5. The parser applies ratings through `services/rating_service.py` using
   the lobby's season, even if it has since closed. Keep rating history
   unique per match and player so retries cannot award Elo twice. Before
   reverting a result, check for later rating events for every participant.

MatchZy enforces the SteamID roster. Keep `matchzy_kick_when_no_match_loaded 1`
in [entrypoint.sh](cs2-server/entrypoint.sh) to cover startup and teardown.
The connect string is public. Do not introduce `sv_password`.

Keep the three secrets independent. MatchZy sends `MATCHZY_WEBHOOK_SECRET`
in `X-Matchzy-Auth`. The config fetch uses a URL signed with
`MATCHZY_CONFIG_AUTH_SECRET`. The optional loadout URL uses
`SKINS_LOADOUT_AUTH_SECRET`. A missing loadout or failed skin push must
allow the match to start with default skins.

## Skins and balances

- Use `services/balance_service.py` for wallet writes. Amounts are cents.
  The append-only `balance_ledger` is authoritative across seasons.
  Keep unique idempotency keys, `ON CONFLICT DO NOTHING RETURNING`, and
  the atomic balance check on debits. A suppressed insert can give an
  unreliable row count.
- The parser pays wins and draws. Voting pays once per match per voter.
  The inhouse worker settles crown and clown awards during idle sweeps.
  Admin settlement must use the same idempotent path.
- The `seed-skins` job refreshes the catalog after migrations. Run
  `make seed-cases` separately after initial seeding or changing case
  designs in `skins/seed.py`. Compare the expected return
  `sum(weight × price) / sum(weight) / case_price` with each design's
  target. Djet uses hand-weighted buckets. Inventory items snapshot the
  price for their rolled wear.
- In-match skins only apply on the inhouse server. Keep the
  [plugin](cs2-server/clownify-skins/ClownifySkins.csproj) dependency on
  `CounterStrikeSharp.API` aligned with `CSSHARP_VERSION` in the
  [server Dockerfile](cs2-server/Dockerfile).

## Frontend conventions

- Make data tables sortable by header click, with a direction arrow on
  the active column. Follow [Kills](frontend/src/pages/MatchDetail/Kills.jsx).
- Reuse `PlayerMultiSelect`, `FriendFilter`, and `RoundFilter`. Render
  weapon and kill tags with `WeaponIcon` and `TagIcon` for asset aliases.
- Use [useMatchTypeFilter](frontend/src/hooks/useMatchTypeFilter.js) for
  the shared match filter. It persists in local storage so shared URLs
  respect each viewer's preference.
- Register feed cards in [FeedItemRegistry.js](frontend/src/components/feed/FeedItemRegistry.js).
  Preserve the fallback for unknown item types and the source-specific
  [match headers](frontend/src/components/match/MatchHeader.jsx).
- `final_score_t` and `final_score_ct` count wins by side. For the scoreboard,
  use `computeTeamScores` in [teams.js](frontend/src/lib/teams.js) to follow
  each team through halftime and overtime swaps.
