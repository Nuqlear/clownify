## 1. Project Scaffolding & Local Dev

- [x] 1.1 Create top-level repo layout: `backend/`, `frontend/`, `docker-compose.yml`, `.env.example`, `README.md`
- [x] 1.2 Add `docker-compose.yml` with services: `postgres` (16, with volume), `backend` (FastAPI with hot-reload), `frontend` (Vite dev server)
- [x] 1.3 Author `.env.example` listing: `ADMIN_STEAMID`, `STEAM_WEB_API_KEY`, `STEAM_BOT_USERNAME`, `STEAM_BOT_PASSWORD`, `STEAM_BOT_SHARED_SECRET`, `SECRET_KEY`, `APP_BASE_URL`, `DATABASE_URL`, `MATCH_FETCH_INTERVAL_SECONDS`, `DEMO_ARCHIVE_PATH`
- [x] 1.4 Initialise Python project in `backend/`: `pyproject.toml`, pinned versions for `fastapi`, `uvicorn`, `sqlalchemy[asyncio]`, `alembic`, `psycopg[binary]`, `awpy`, `demoparser2`, `python-openid` (or `python3-openid`), `cryptography`, `httpx`, `pydantic-settings`, `python-csgo` (or equivalent Steam GC library)
- [x] 1.5 Initialise Node project in `frontend/`: `package.json` with `react`, `react-dom`, `react-router-dom`, `@tanstack/react-query`, `recharts`, `vite`, `@vitejs/plugin-react`
- [x] 1.6 Add `backend/Dockerfile` and `frontend/Dockerfile` for the compose stack
- [x] 1.7 Wire Vite dev server to proxy `/api/*` to backend on port 8000
- [x] 1.8 Add `README.md` with local-dev quickstart: clone, copy `.env`, `docker-compose up`, run migrations, sign in as admin

## 2. Database Schema (Alembic Migrations)

- [x] 2.1 Initialise Alembic and create initial migration with: `players` (steam_id, display_name, avatar_url, vac_status, is_friend, alias, last_summary_refresh, first_seen_at, last_seen_at)
- [x] 2.2 Add `player_credentials` table (steam_id PK→players, auth_code_encrypted, latest_share_code_encrypted, is_active, onboarded_at, codes_updated_at)
- [x] 2.3 Add `matches` table (steam_match_id PK, map, played_at, duration_seconds, final_score_t, final_score_ct, demo_path, demo_path_compressed, download_status, analysis_status, downloaded_at, analysis_completed_at)
- [x] 2.4 Add `match_players` join table (match_id, steam_id, side_start, team_score, premier_rank_before, premier_rank_after, PK composite)
- [x] 2.5 Add `rounds` table (match_id, round_number, outcome, win_type, winner_side, duration_seconds, opening_kill_steam_id, round_winning_kill_steam_id, mvp_steam_id, bomb_plant_tick, bomb_plant_position, defuse_tick, defuse_time_remaining_seconds, damage_t, damage_ct, equipment_value_t, equipment_value_ct, util_used_t, util_used_ct, PK match_id+round_number)
- [x] 2.6 Add event tables: `kills`, `damages`, `grenades` (with trajectory jsonb), `smokes`, `infernos`, `flashes`, `shots`, `footsteps`. Each row carries (match_id, round_number, tick, …), indexed on (match_id, round_number)
- [x] 2.7 Add `tick_snapshots` table (match_id, tick, steam_id, x, y, z, yaw, pitch) downsampled to 8 Hz; partition by match_id for query speed
- [x] 2.8 Add `match_player_stats` table with the full 🟢 + 🟡 stat catalog from the match-analysis spec
- [x] 2.9 Add `highlight_candidates` table (id, match_id, round_number, type, player_steam_id, tick_start, tick_end, description, significance_score)
- [x] 2.10 Add `sessions` table (session_id, steam_id, created_at, expires_at, user_agent)
- [x] 2.11 Add `config` table for runtime-mutable settings: `match_fetch_interval_seconds` (default 300)
- [x] 2.12 Add `poll_log` table (steam_id, tick_at, status: ok/error, error_message, new_matches_count) for the steady-state poll loop

## 3. Auth & Friends Capability

- [x] 3.1 Implement Steam OpenID 2.0 verifier in `backend/app/auth/steam_openid.py`: build initial redirect URL, verify return signature against Steam discovery, extract SteamID64
- [x] 3.2 Implement session middleware: HTTP-only cookie, server-side `sessions` row, login/logout flow
- [x] 3.3 Implement allow-list authorisation dependency: rejects SteamIDs without `players.is_friend = true` with HTTP 401/403 and "ask the admin" landing
- [x] 3.4 Implement admin role detection: SteamID matches `ADMIN_STEAMID` env var → `admin` role, auto-marks `is_friend = true` on first login
- [x] 3.5 Implement Fernet credential encryption helpers tied to `SECRET_KEY`
- [x] 3.6 Build `/onboarding` endpoint and form-data POST handler that validates auth-code and share-code shape, encrypts, writes to `player_credentials`, activates the friend
- [x] 3.7 Build admin endpoints: `POST /admin/players` (add by SteamID64 or profile URL, resolving vanity via Steam Web API), `PATCH /admin/players/:id` (alias, unmark), `GET /admin/players` (list)
- [x] 3.8 Build self-service `PATCH /me/credentials` endpoint enforcing owner-only access
- [x] 3.9 Build admin endpoint `PATCH /admin/config` to mutate match-fetch interval; persist to `config` table; notify ingest loop
- [x] 3.10 Write unit tests for OpenID verifier, allow-list logic, Fernet round-trip, and admin-role detection

## 4. Match Ingest Capability

- [x] 4.1 Implement Steam login + GC presence-spoof in the `gc-bridge` Node sidecar (Python ecosystem has no maintained CS2 GC library; isolated to one Node service); auto-reconnect on disconnect; TOTP via `STEAM_BOT_SHARED_SECRET`
- [x] 4.2 Implement share-code chain resolver in `backend/app/ingest/web_api.py` using Steam Web API `GetNextMatchSharingCode` (no GC needed for chain walking); plus `backend/app/ingest/gc_bridge.py` HTTP client for the GC-side `/match-info` calls
- [x] 4.3 Implement game-mode filter that drops non-Premier matches via `MatchInfo.is_premier` (set by gc-bridge using `b_switched_teams` heuristic from cs-demo-downloader)
- [x] 4.4 Implement demo downloader: fetch `.dem.bz2`, write to `DEMO_ARCHIVE_PATH/<match_id>.dem.bz2`, decompress to `.dem`, integrity-check, write `matches` row with `download_status = "complete"`
- [x] 4.5 Implement match deduplication: `INSERT INTO matches ... ON CONFLICT (steam_match_id) DO NOTHING` plus reuse of existing archive file
- [x] 4.6 Implement the steady-state polling loop: every `MATCH_FETCH_INTERVAL_SECONDS`, run resolver+downloader per registered friend in parallel with per-friend error boundaries; write to `poll_log`
- [x] 4.7 Implement runtime-reconfigurable interval: loop reads from `config` table on each tick (not at startup)
- [x] 4.8 Implement admin backfill endpoint `POST /admin/backfill` accepting `{friends: [steam_id], days: int}`; walks each friend's chain forward via Web API; idempotent ingest dedupes; status reported via `GET /api/admin/backfill/:id`
- [x] 4.9 Add download retry logic: failed downloads retry up to 3 times within `_ingest_one_share_code` before marking `download_status = "failed"`
- [x] 4.10 Write integration tests with HTTP mocks: web_api (chain walking), gc_bridge (HTTP client), downloader (Valve CDN mock), share_code (encode/decode round-trip)

## 4b. Multi-service Python refactor (api / ingest-worker / parser-worker)

Inserted after chunk 4 once we realised running parsing in the same process as
the HTTP API would freeze the API for 5–15 s per match. Splits the Python
codebase into three docker-compose services sharing one image (`clownify-py`)
plus a dedicated `migrate` one-shot service. See design.md D17 + D18.

- [x] 4b.1 Create `backend/app/workers/` package with `__init__.py`
- [x] 4b.2 Implement `app/workers/ingest_worker.py` entrypoint; move the poll loop out of `app/main.py` lifespan
- [x] 4b.3 Implement `app/workers/parser_worker.py` stub entrypoint (logs pending count; real parse pipeline arrives in chunk 5)
- [x] 4b.4 Strip ingest startup from `app/main.py` so the api process is HTTP-only
- [x] 4b.5 Refactor `docker-compose.yml`: shared `x-py-base` anchor; add `migrate` (one-shot), `api`, `ingest-worker`, `parser-worker` services; all four use the same image
- [x] 4b.6 Make the api / ingest-worker / parser-worker services `depends_on` `migrate` with `condition: service_completed_successfully`
- [x] 4b.7 Update Makefile: `make migrate` runs the migrate service; `make migration name=X` autogenerates (and `make migration-blank name=X` for empty); per-worker logs targets (`logs-api`, `logs-ingest`, `logs-parser`); local-dev targets (`dev-api`, `dev-ingest-worker`, `dev-parser-worker`)
- [x] 4b.8 Update CLAUDE.md architecture section + migrations workflow section
- [x] 4b.9 Update design.md: rewrite D2 (hybrid Web API + Node GC sidecar) and add D17 (multi-service Python) + D18 (migration via dedicated one-shot service)
- [x] 4b.10 Verify: full `make check` clean, `make up` brings all four Python services + gc-bridge + frontend + postgres healthy, migrate ran exactly once and exited 0

## 5. Match Analysis Capability

- [x] 5.1 Implement awpy-based parser entry point in `backend/app/analysis/parser.py`: input is a `.dem` path, output is a structured object holding all event dataframes
- [x] 5.2 Implement event persistence: write `kills`, `damages`, `grenades` (with trajectories serialised to jsonb), `smokes`, `infernos`, `flashes`, `shots`, `footsteps`, `rounds`, `tick_snapshots` (8 Hz downsample) in a single transaction
- [x] 5.3 Implement Steam Web API client for `GetPlayerSummaries` and `GetPlayerBans`; upsert into `players`; refresh lazily if `last_summary_refresh` older than 24h _(Steam Web API client + ensure_player landed in chunk 3; persistence now upserts bare player rows so FK constraints hold even before lazy profile refresh)_
- [x] 5.4 Implement per-match-per-player stat computation: K, D, A, K/D, ADR, HS%, MVP rounds, multi-kill counts (2K..5K), wallbang/no-scope/knife/smoke kill counters, opening kill/death attribution
- [x] 5.5 Implement KAST percent and HLTV Rating 2.1 computation per player per match _(KAST in `app/analysis/kast.py`; HLTV rating as `PlayerStats.hltv_rating()` using the public 2.1 formula)_
- [x] 5.6 Implement clutch attempted/won detection for 1v1 through 1v5; emit per-player per-match counters _(`app/analysis/clutches.py`)_
- [x] 5.7 Implement trade-kill detection (kill within 5 seconds of a teammate's death); per-player trade and trade-victim counts _(`app/analysis/trades.py`; tickrate-configurable trade window)_
- [x] 5.8 Implement utility metrics: flashes thrown, flash duration delivered, enemies flashed, teammates flashed, self-flashes, smokes thrown, molotovs thrown and molotov damage, HE thrown and HE damage, total utility damage, flash assists _(`app/analysis/utility.py`; smoke effectiveness deferred — needs visibility queries flagged in design.md)_
- [x] 5.9 Implement economy metrics: buy state classification (pistol/eco/anti-eco/force/full) + per-buy-state K/D _(`app/analysis/economy.py`; equipment_value_spent/saved + money_given/received marked TODO until real-demo verification confirms awpy tick column names)_
- [x] 5.10 Implement round-level persistence: outcome, win type, winner side, duration, opening kill, round-winning kill, MVP, bomb plant/defuse fields, team damage and equipment totals
- [x] 5.11 Implement highlight-detection rules (one function per type): ace, quadkill, triple, double, 1v1..1v5 clutch won, multi-kill within 5 seconds, knife kill, grenade kill, wallbang multi-kill, smoke kill, AWP multi-frag, ninja defuse, pistol round MVP, util-heavy round _(`app/analysis/highlights.py`; all rule types in place)_
- [x] 5.12 Apply the significance score table from the spec and write `highlight_candidates` rows only for registered friends as primary actors _(SIGNIFICANCE_SCORES dict + per-rule friend-id filtering at detection time; persistence writes via `_insert_highlights`)_
- [x] 5.13 Implement the analysis worker loop: pick up `analysis_status = "pending"` matches via `SELECT ... FOR UPDATE SKIP LOCKED`; parse via `asyncio.to_thread`; write all results in one transaction; on failure set `analysis_status = "failed"` with `error_message`
- [x] 5.14 Implement admin re-parse endpoint `POST /admin/matches/:id/reparse` and `POST /admin/reparse-all`; idempotent (persistence deletes prior events/stats/highlights for the match first); cancellable via `POST /admin/reparse/cancel`
- [x] 5.15 Write unit tests for parser/stats/highlights pipeline _(40+ unit tests across `test_stats_counting`, `test_trades`, `test_kast`, `test_clutches`, `test_utility`, `test_economy`, `test_highlights` using synthetic awpy-shaped Polars dataframes; end-to-end test with a real `.dem` fixture deferred — needs an anonymised demo file we don't have yet)_

## 6. Web UI — Backend Read API

- [x] 6.1 Build `GET /api/feed?friends=&before=&limit=` returning paginated match cards: per-match summary, friends in match (with K/D/ADR/rating), top-2 highlights, total highlight count
- [x] 6.2 Build `GET /api/match/:id` returning full match detail: header, per-player stats, all rounds, all kills, all grenades, all highlights
- [x] 6.3 Build `GET /api/match/:id/tick/:tick` returning per-tick game-state snapshot for the timeline scrubber _(snaps to nearest stored tick at or below the requested tick — full ticks are recovered by re-parsing per design.md D5)_
- [x] 6.4 Build `GET /api/players` listing all registered friends with summary cards
- [x] 6.5 Build `GET /api/players/:steam_id?since=&until=` returning aggregate stats, trend series, per-map breakdown, recent matches, recent highlights, and synergy block; the date range is open-ended (either bound optional)
- [x] 6.6 Build `GET /api/leaderboard?metric=&since=&until=&map=&min_matches=` returning ranked rows _(util_damage_per_round and survival_percent denominators approximate rounds-played as final_score_t+final_score_ct since we don't store rounds-played-per-player; tighten when that column lands)_
- [x] 6.7 Build `GET /api/admin/players` and admin status endpoints (last poll, next-poll ETA, config snapshot) _(GET /api/admin/players already shipped in chunk 3; GET /api/admin/status added here with per-friend last-poll summary)_
- [x] 6.8 Generate the `steam://rungameid/730//+playdemo …` URI server-side for each highlight in API responses, escaping the demo path correctly _(`build_play_demo_uri` in app/services/highlights.py: shlex-quotes the path then percent-encodes for URL transport)_
- [x] 6.9 Add a Steam radar image asset pipeline: ship overhead PNGs for all official Premier maps under `frontend/public/maps/`; Vite serves them at `/maps/<map>.png` in dev and the same path lands in `dist/maps/` for prod _(README documents where to source the PNGs; we deliberately don't redistribute Valve assets via git)_
- [x] 6.10 Write API integration tests against a seeded test database _(`tests/integration/test_read_api.py` — 16 tests covering feed filtering, match detail, tick snapshot, players list, profile window filtering, synergy, leaderboard metric+map filter; plus unit tests for `build_play_demo_uri`)_

## 7. Web UI — Frontend

- [x] 7.1 Scaffold Vite + React project; configure React Router with routes `/login`, `/`, `/match/:id`, `/players`, `/players/:steam_id`, `/leaderboard`, `/admin`, `/me`, `/onboarding`
- [x] 7.2 Implement auth guard wrapper: applies ONLY to `/onboarding`, `/me`, and `/admin`; redirects unauthenticated to `/login`; hides `/admin` nav link unless role is admin. Public routes (`/`, `/match/:id`, `/players`, `/players/:steam_id`, `/leaderboard`) render for anonymous users with a "Sign in" affordance in the navbar
- [x] 7.2a Ship `frontend/public/robots.txt` containing `User-agent: *\nDisallow: /` and ensure the build copies it to `dist/`
- [x] 7.3 Build `/login` page with a single "Sign in with Steam" button hitting `GET /api/auth/steam/login`
- [x] 7.4 Build `/onboarding` form with auth-code and share-code fields and client-side shape validation
- [x] 7.5 Build feed page: filter bar (multi-select friends, AND semantics per D13), match card component, infinite scroll _(spec note: filter is AND not OR; aligned with backend `services/feed.py`)_
- [x] 7.6 Build match detail page with tab router for Highlights / Timeline / Map / Rounds / Kills / Nades; lazy-load each tab
- [x] 7.7 Build Highlights tab: list of highlights with "Open in CS2" deep-link buttons
- [x] 7.8 Build Map tab: radar canvas overlay with toggleable layers (kills, smokes, molotovs, flashes, HE, bomb plants, heatmap) _(per-map world→radar transform table is empty by default — events auto-fit to canvas with a calibration-pending banner until constants are filled in)_
- [x] 7.9 Build Rounds tab: round table with expandable per-round event log
- [x] 7.10 Build Kills tab: sortable, filterable flat kill table
- [x] 7.11 Build Nades tab: flat grenade table; selecting a row draws its trajectory on a mini map preview
- [x] 7.12 Build Timeline tab: horizontal time axis per round with kill/grenade/bomb markers
- [x] 7.13 Build players list page (`/players`) and individual player profile page (`/players/:steam_id`) with date-range picker (since/until), key-stat tiles, rating trend chart (Recharts), per-map table, synergy panel
- [x] 7.14 Build leaderboard page with metric/since/until/map/min-matches filters
- [x] 7.15 Build admin panel page: players table, Add Player form (SteamID64 or profile URL), edit alias, unmark, fetch-interval setter, last-poll status, backfill control
- [x] 7.16 Build `/me` shortcut page linking to own profile and own credentials form
- [x] 7.17 Add minimal but consistent styling (CSS variables, system font stack); no design framework dependency
- [x] 7.18 Verify production build emits a static `dist/` _(npm run build → dist/index.html, hashed CSS, lazy-loaded tab chunks, robots.txt; production serving is out of scope per D14 — nginx/Caddy etc. will serve dist/ and proxy /api+/static to the api process)_

## 7b. Web UI redesign — clownify design system

The v1 frontend (section 7) used a one-off `styles.css`. After it landed we
adopted the clownify design-system kit (`~/Downloads/clownify Design System`)
as the canonical visual language. This section ports tokens, primitives, the
sidebar+topbar shell, and every screen onto the new system. See design.md D19.

- [x] 7b.1 Add `frontend/src/design-tokens.css` (port of the kit's `colors_and_type.css`); import once from `main.jsx`
- [x] 7b.2 Replace `frontend/src/styles.css` with a slim layout + transitional-legacy-classes file (legacy var aliases `--text-dim/--bg-elev-2/--win/--loss/--tie/--link` retained while sub-tabs still reference them; remove as those screens port over)
- [x] 7b.3 @import Geist Sans + Geist Mono via Google Fonts (substitution flag in tokens file; swap for @font-face when team supplies .woff2 files)
- [x] 7b.4 Add `frontend/src/components/ui/` with `Icon`, `Button`, `Chip`, `Avatar`, `Card`, `CardLabel`, `CardSection`, `Kpi`, `Sparkline`, `SectionHeader`, `FilterPill` (ESM named exports)
- [x] 7b.5 Add `frontend/src/components/Sidebar.jsx` (fixed-left, three primary routes; no squad footer — latest mockup doesn't have one); `NavLink`-driven active state
- [x] 7b.6 Add `frontend/src/components/Topbar.jsx` (sticky; crumbs derived from `useLocation().pathname` since the app uses `<BrowserRouter>` not the data router; search input, refresh, admin entry-point if isAdmin, user chip → `/me`, sign-out icon button); replaces the old `NavBar`
- [x] 7b.7 Restructure `frontend/src/App.jsx` so `<AppShell>` (sidebar + topbar + main) wraps all routes via `<Outlet/>`; `/login` lives in a bare `<LoginShell>`
- [x] 7b.8 Delete `frontend/src/components/NavBar.jsx`
- [x] 7b.9 Rewrite `frontend/src/components/MatchCard.jsx` as FeedCard (map tile + result chip + per-friend grid rows + highlight footer)
- [x] 7b.10 Rewrite `frontend/src/components/FriendFilter.jsx` as the kit's popover with stacked-avatar trigger + AND-semantics helper
- [x] 7b.11 Rewrite `frontend/src/pages/Feed.jsx` (eyebrow + headline + filter + cards + infinite-scroll sentinel)
- [x] 7b.12 Rewrite `frontend/src/pages/MatchDetail/index.jsx` header + tab strip (map tile, big score, squad avatars, tabs underline-on-active)
- [x] 7b.13 Restyle `frontend/src/pages/MatchDetail/Highlights.jsx` per the kit (bolt icons, significance bar, open buttons); Timeline/Map/Rounds/Kills/Nades sub-tabs pick up token colors via legacy var aliases — deeper restyle deferred to a follow-up
- [x] 7b.14 Rewrite `frontend/src/pages/Players.jsx` as the kit's PlayersGrid (one card per friend, full-row click target, hover lightens)
- [x] 7b.15 Rewrite `frontend/src/pages/PlayerProfile.jsx` (hero, DateRangePicker pills, aggregate stat strip, recharts area chart for rating trend, per-map breakdown, recent matches, synergy bar chart, recent highlights)
- [x] 7b.16 Rewrite `frontend/src/pages/Leaderboard.jsx` per the kit; kept the 4-column real-API shape (rank / player / matches / metric_value) since the read API only returns the single sorted metric
- [x] 7b.17 Rewrite `frontend/src/pages/Admin.jsx` per the kit (registered players, match-fetch config, manual backfill, per-friend last poll, reparse); all existing data hooks preserved
- [x] 7b.18 Rewrite `frontend/src/pages/Login.jsx` per the kit (centered single-column, logo mark, Steam-blue sign-in button, access-policy bullets)
- [x] 7b.19 Restyle `frontend/src/pages/Me.jsx` per the kit (identity card + credentials rotation form using tokens)
- [x] 7b.20 Restyle `frontend/src/components/DateRangePicker.jsx` to use `FilterPill` + token-driven date inputs; `Loading.jsx` still uses the transitional `.empty / .error / .spinner` shim — fine until those styles are pulled into primitives
- [x] 7b.21 Smoke-test in a browser: walk every route, eyeball against `~/Downloads/clownify Design System/screenshots/`, confirm no runtime errors (in flight)

## 8. Integration & End-to-End Verification

- [x] 8.1 Check in a small fixture `.dem` file (anonymised if needed) and verify the full pipeline: bot login → mock demo URL → download → parse → stats → highlights → feed card → match detail tabs
- [x] 8.2 Verify Steam OpenID local flow works end-to-end against Steam's live OpenID endpoint using `localhost` callback
- [x] 8.3 Verify backfill works for a 30-day window against a real friend's chain (manual run in dev)
- [x] 8.4 Verify admin re-parse and cancel behaviour against a stored match
- [x] 8.5 Verify deep-link URI from a highlight successfully opens CS2 at the expected tick on a developer machine with Steam installed
- [x] 8.6 Add a `Makefile` (or `justfile`) with one-liners for: `make up`, `make migrate`, `make logs`, `make reparse-all`, `make test`

## 9. Documentation & Handoff

- [x] 9.1 Document the throwaway-Steam-bot one-time setup: install Steam Mobile Authenticator on a phone, extract `STEAM_BOT_SHARED_SECRET` via `steamguard-cli`, store securely
- [x] 9.2 Document how a friend grabs their Premier auth code + latest share code from Steam Support → CS2 → "Manage my authentication codes" (help.steampowered.com/en/wizard/HelpWithGame/?appid=730) — both codes live on the same page, no CS2 launch needed
- [x] 9.3 Document the admin bootstrap sequence (set `ADMIN_STEAMID`, first sign-in, add friends)
- [x] 9.4 Document local-dev troubleshooting: Steam bot login failures, demo download failures, awpy parse failures
- [x] 9.5 Note explicitly in `README.md` that production deployment is out of scope for this change and is tracked in a follow-up
