## 1. Project Scaffolding & Local Dev

- [ ] 1.1 Create top-level repo layout: `backend/`, `frontend/`, `docker-compose.yml`, `.env.example`, `README.md`
- [ ] 1.2 Add `docker-compose.yml` with services: `postgres` (16, with volume), `backend` (FastAPI with hot-reload), `frontend` (Vite dev server)
- [ ] 1.3 Author `.env.example` listing: `ADMIN_STEAMID`, `STEAM_WEB_API_KEY`, `STEAM_BOT_USERNAME`, `STEAM_BOT_PASSWORD`, `STEAM_BOT_SHARED_SECRET`, `SECRET_KEY`, `APP_BASE_URL`, `DATABASE_URL`, `MATCH_FETCH_INTERVAL_SECONDS`, `DEMO_ARCHIVE_PATH`
- [ ] 1.4 Initialise Python project in `backend/`: `pyproject.toml`, pinned versions for `fastapi`, `uvicorn`, `sqlalchemy[asyncio]`, `alembic`, `psycopg[binary]`, `awpy`, `demoparser2`, `python-openid` (or `python3-openid`), `cryptography`, `httpx`, `pydantic-settings`, `python-csgo` (or equivalent Steam GC library)
- [ ] 1.5 Initialise Node project in `frontend/`: `package.json` with `react`, `react-dom`, `react-router-dom`, `@tanstack/react-query`, `recharts`, `vite`, `@vitejs/plugin-react`
- [ ] 1.6 Add `backend/Dockerfile` and `frontend/Dockerfile` for the compose stack
- [ ] 1.7 Wire Vite dev server to proxy `/api/*` to backend on port 8000
- [ ] 1.8 Add `README.md` with local-dev quickstart: clone, copy `.env`, `docker-compose up`, run migrations, sign in as admin

## 2. Database Schema (Alembic Migrations)

- [ ] 2.1 Initialise Alembic and create initial migration with: `players` (steam_id, display_name, avatar_url, vac_status, is_friend, alias, last_summary_refresh, first_seen_at, last_seen_at)
- [ ] 2.2 Add `player_credentials` table (steam_id PK→players, auth_code_encrypted, latest_share_code_encrypted, is_active, onboarded_at, codes_updated_at)
- [ ] 2.3 Add `matches` table (steam_match_id PK, map, played_at, duration_seconds, final_score_t, final_score_ct, demo_path, demo_path_compressed, download_status, analysis_status, downloaded_at, analysis_completed_at)
- [ ] 2.4 Add `match_players` join table (match_id, steam_id, side_start, team_score, premier_rank_before, premier_rank_after, PK composite)
- [ ] 2.5 Add `rounds` table (match_id, round_number, outcome, win_type, winner_side, duration_seconds, opening_kill_steam_id, round_winning_kill_steam_id, mvp_steam_id, bomb_plant_tick, bomb_plant_position, defuse_tick, defuse_time_remaining_seconds, damage_t, damage_ct, equipment_value_t, equipment_value_ct, util_used_t, util_used_ct, PK match_id+round_number)
- [ ] 2.6 Add event tables: `kills`, `damages`, `grenades` (with trajectory jsonb), `smokes`, `infernos`, `flashes`, `shots`, `footsteps`. Each row carries (match_id, round_number, tick, …), indexed on (match_id, round_number)
- [ ] 2.7 Add `tick_snapshots` table (match_id, tick, steam_id, x, y, z, yaw, pitch) downsampled to 8 Hz; partition by match_id for query speed
- [ ] 2.8 Add `match_player_stats` table with the full 🟢 + 🟡 stat catalog from the match-analysis spec
- [ ] 2.9 Add `highlight_candidates` table (id, match_id, round_number, type, player_steam_id, tick_start, tick_end, description, significance_score)
- [ ] 2.10 Add `sessions` table (session_id, steam_id, created_at, expires_at, user_agent)
- [ ] 2.11 Add `config` table for runtime-mutable settings: `match_fetch_interval_seconds` (default 300)
- [ ] 2.12 Add `poll_log` table (steam_id, tick_at, status: ok/error, error_message, new_matches_count) for the steady-state poll loop

## 3. Auth & Friends Capability

- [ ] 3.1 Implement Steam OpenID 2.0 verifier in `backend/app/auth/steam_openid.py`: build initial redirect URL, verify return signature against Steam discovery, extract SteamID64
- [ ] 3.2 Implement session middleware: HTTP-only cookie, server-side `sessions` row, login/logout flow
- [ ] 3.3 Implement allow-list authorisation dependency: rejects SteamIDs without `players.is_friend = true` with HTTP 401/403 and "ask the admin" landing
- [ ] 3.4 Implement admin role detection: SteamID matches `ADMIN_STEAMID` env var → `admin` role, auto-marks `is_friend = true` on first login
- [ ] 3.5 Implement Fernet credential encryption helpers tied to `SECRET_KEY`
- [ ] 3.6 Build `/onboarding` endpoint and form-data POST handler that validates auth-code and share-code shape, encrypts, writes to `player_credentials`, activates the friend
- [ ] 3.7 Build admin endpoints: `POST /admin/players` (add by SteamID64 or profile URL, resolving vanity via Steam Web API), `PATCH /admin/players/:id` (alias, unmark), `GET /admin/players` (list)
- [ ] 3.8 Build self-service `PATCH /me/credentials` endpoint enforcing owner-only access
- [ ] 3.9 Build admin endpoint `PATCH /admin/config` to mutate match-fetch interval; persist to `config` table; notify ingest loop
- [ ] 3.10 Write unit tests for OpenID verifier, allow-list logic, Fernet round-trip, and admin-role detection

## 4. Match Ingest Capability

- [ ] 4.1 Implement Steam login + GC presence-spoof in `backend/app/ingest/steam_bot.py` using a Steam library (e.g. `python-csgo`); auto-reconnect on disconnect; TOTP via `STEAM_BOT_SHARED_SECRET`
- [ ] 4.2 Implement share-code chain resolver: given (steam_id, auth_code, last_share_code), call the GC for next share code in the chain; loop until end-of-chain; return list of (match_id, share_code, demo_url)
- [ ] 4.3 Implement game-mode filter that drops non-Premier matches at the resolver layer
- [ ] 4.4 Implement demo downloader: fetch `.dem.bz2`, write to `DEMO_ARCHIVE_PATH/<match_id>.dem.bz2`, decompress to `.dem`, integrity-check, write `matches` row with `download_status = "complete"`
- [ ] 4.5 Implement match deduplication: `INSERT INTO matches ... ON CONFLICT (steam_match_id) DO NOTHING` plus reuse of existing archive file
- [ ] 4.6 Implement the steady-state polling loop: every `MATCH_FETCH_INTERVAL_SECONDS`, run resolver+downloader per registered friend in parallel with per-friend error boundaries; write to `poll_log`
- [ ] 4.7 Implement runtime-reconfigurable interval: loop reads from `config` table on each tick (not at startup)
- [ ] 4.8 Implement admin backfill endpoint `POST /admin/backfill` accepting `{friends: [steam_id], days: int}`; walk each friend's chain backwards up to `min(days, 30)`; ingest discovered matches chronologically; report progress through Server-Sent Events or polling
- [ ] 4.9 Add download retry logic: failed downloads retry up to 3 times across subsequent polls before being marked `download_status = "failed"`
- [ ] 4.10 Write integration test: fixture demo URL served from a local HTTP mock; verify dedup, decompression, and `matches` row state

## 5. Match Analysis Capability

- [ ] 5.1 Implement awpy-based parser entry point in `backend/app/analysis/parser.py`: input is a `.dem` path, output is a structured object holding all event dataframes
- [ ] 5.2 Implement event persistence: write `kills`, `damages`, `grenades` (with trajectories serialised to jsonb), `smokes`, `infernos`, `flashes`, `shots`, `footsteps`, `rounds`, `tick_snapshots` (8 Hz downsample) in a single transaction
- [ ] 5.3 Implement Steam Web API client for `GetPlayerSummaries` and `GetPlayerBans`; upsert into `players`; refresh lazily if `last_summary_refresh` older than 24h
- [ ] 5.4 Implement per-match-per-player stat computation: K, D, A, K/D, ADR, HS%, MVP rounds, multi-kill counts (2K..5K), wallbang/no-scope/knife/smoke kill counters, opening kill/death attribution
- [ ] 5.5 Implement KAST percent and HLTV Rating 2.1 computation per player per match
- [ ] 5.6 Implement clutch attempted/won detection for 1v1 through 1v5; emit per-player per-match counters
- [ ] 5.7 Implement trade-kill detection (kill within 5 seconds of a teammate's death); per-player trade and trade-victim counts
- [ ] 5.8 Implement utility metrics: flashes thrown, flash duration delivered, enemies flashed, teammates flashed, self-flashes, smokes thrown, smoke effectiveness percent, molotovs thrown and molotov damage, HE thrown and HE damage, total utility damage, flash assists
- [ ] 5.9 Implement economy metrics: buy state classification (pistol/eco/anti-eco/force/full), equipment value spent/saved, money given/received, saves, per-buy-state K/D
- [ ] 5.10 Implement round-level persistence: outcome, win type, winner side, duration, opening kill, round-winning kill, MVP, bomb plant/defuse fields, team damage and equipment totals
- [ ] 5.11 Implement highlight-detection rules (one function per type): ace, quadkill, triple, double, 1v1..1v5 clutch won, multi-kill within 5 seconds, knife kill, grenade kill, wallbang multi-kill, smoke kill, AWP multi-frag, ninja defuse, pistol round MVP, util-heavy round
- [ ] 5.12 Apply the significance score table from the spec and write `highlight_candidates` rows only for registered friends as primary actors
- [ ] 5.13 Implement the analysis worker loop: pick up `analysis_status = "pending"` matches; parse; write all results in one transaction; on failure set `analysis_status = "failed"` with `error_message`
- [ ] 5.14 Implement admin re-parse endpoint `POST /admin/matches/:id/reparse` and `POST /admin/reparse-all`; idempotent (deletes prior events/stats/highlights for the match first); cancellable via `POST /admin/reparse/cancel`
- [ ] 5.15 Write unit tests using a checked-in tiny demo fixture: assert kill counts, stat totals, highlight rows, and idempotent re-parse

## 6. Web UI — Backend Read API

- [ ] 6.1 Build `GET /api/feed?friends=&before=&limit=` returning paginated match cards: per-match summary, friends in match (with K/D/ADR/rating), top-2 highlights, total highlight count
- [ ] 6.2 Build `GET /api/match/:id` returning full match detail: header, per-player stats, all rounds, all kills, all grenades, all highlights
- [ ] 6.3 Build `GET /api/match/:id/tick/:tick` returning per-tick game-state snapshot for the timeline scrubber
- [ ] 6.4 Build `GET /api/players` listing all registered friends with summary cards
- [ ] 6.5 Build `GET /api/players/:steam_id?window=` returning aggregate stats, trend series, per-map breakdown, recent matches, recent highlights, and synergy block; window in (`all`, `30d`, `7d`, `season`)
- [ ] 6.6 Build `GET /api/leaderboard?metric=&window=&map=&min_matches=` returning ranked rows
- [ ] 6.7 Build `GET /api/admin/players` and admin status endpoints (last poll, next-poll ETA, config snapshot)
- [ ] 6.8 Generate the `steam://rungameid/730//+playdemo …` URI server-side for each highlight in API responses, escaping the demo path correctly
- [ ] 6.9 Add a Steam radar image asset pipeline: ship overhead PNGs for all official Premier maps under `backend/app/static/maps/`; expose under `/static/maps/<map>.png`
- [ ] 6.10 Write API integration tests against a seeded test database

## 7. Web UI — Frontend

- [ ] 7.1 Scaffold Vite + React project; configure React Router with routes `/login`, `/`, `/match/:id`, `/players`, `/players/:steam_id`, `/leaderboard`, `/admin`, `/me`, `/onboarding`
- [ ] 7.2 Implement auth guard wrapper: applies ONLY to `/onboarding`, `/me`, and `/admin`; redirects unauthenticated to `/login`; hides `/admin` nav link unless role is admin. Public routes (`/`, `/match/:id`, `/players`, `/players/:steam_id`, `/leaderboard`) render for anonymous users with a "Sign in" affordance in the navbar
- [ ] 7.2a Ship `frontend/public/robots.txt` containing `User-agent: *\nDisallow: /` and ensure the build copies it to `dist/`
- [ ] 7.3 Build `/login` page with a single "Sign in with Steam" button hitting `GET /api/auth/steam/login`
- [ ] 7.4 Build `/onboarding` form with auth-code and share-code fields and client-side shape validation
- [ ] 7.5 Build feed page: filter bar (multi-select friends, OR), match card component, infinite scroll
- [ ] 7.6 Build match detail page with tab router for Highlights / Timeline / Map / Rounds / Kills / Nades; lazy-load each tab
- [ ] 7.7 Build Highlights tab: list of highlights with "Open in CS2" deep-link buttons
- [ ] 7.8 Build Map tab: radar canvas overlay with toggleable layers (kills, smokes, molotovs, flashes, HE, bomb plants, heatmap); click marker → popup
- [ ] 7.9 Build Rounds tab: round table with expandable per-round event log
- [ ] 7.10 Build Kills tab: sortable, filterable flat kill table
- [ ] 7.11 Build Nades tab: flat grenade table; selecting a row draws its trajectory on a mini map preview
- [ ] 7.12 Build Timeline tab: horizontal time axis per round with kill/grenade/bomb markers
- [ ] 7.13 Build players list page (`/players`) and individual player profile page (`/players/:steam_id`) with time-window selector, key-stat tiles, rating trend chart (Recharts), per-map table, synergy panel
- [ ] 7.14 Build leaderboard page with metric/window/map/min-matches filters
- [ ] 7.15 Build admin panel page: players table, Add Player form (SteamID64 or profile URL), edit alias, unmark, fetch-interval setter, last-poll status, backfill control
- [ ] 7.16 Build `/me` shortcut page linking to own profile and own credentials form
- [ ] 7.17 Add minimal but consistent styling (CSS variables, system font stack); no design framework dependency
- [ ] 7.18 Verify production build emits a static `dist/` and that the backend can serve it under `/`

## 8. Integration & End-to-End Verification

- [ ] 8.1 Check in a small fixture `.dem` file (anonymised if needed) and verify the full pipeline: bot login → mock demo URL → download → parse → stats → highlights → feed card → match detail tabs
- [ ] 8.2 Verify Steam OpenID local flow works end-to-end against Steam's live OpenID endpoint using `localhost` callback
- [ ] 8.3 Verify backfill works for a 30-day window against a real friend's chain (manual run in dev)
- [ ] 8.4 Verify admin re-parse and cancel behaviour against a stored match
- [ ] 8.5 Verify deep-link URI from a highlight successfully opens CS2 at the expected tick on a developer machine with Steam installed
- [ ] 8.6 Add a `Makefile` (or `justfile`) with one-liners for: `make up`, `make migrate`, `make logs`, `make reparse-all`, `make test`

## 9. Documentation & Handoff

- [ ] 9.1 Document the throwaway-Steam-bot one-time setup: install Steam Mobile Authenticator on a phone, extract `STEAM_BOT_SHARED_SECRET` via `steamguard-cli`, store securely
- [ ] 9.2 Document how a friend generates their Premier auth code (CS2 → Watch → Your Matches → "Help me share matches with 3rd-party")
- [ ] 9.3 Document the admin bootstrap sequence (set `ADMIN_STEAMID`, first sign-in, add friends)
- [ ] 9.4 Document local-dev troubleshooting: Steam bot login failures, demo download failures, awpy parse failures
- [ ] 9.5 Note explicitly in `README.md` that production deployment is out of scope for this change and is tracked in a follow-up
