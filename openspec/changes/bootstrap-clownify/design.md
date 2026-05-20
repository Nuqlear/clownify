## Context

Clownify is a greenfield project: a self-hosted, multi-user CS2 Premier stats and analysis dashboard for a small group of friends. The system runs on the admin's existing Linux server (CPU and RAM ample, no GPU). It ingests Premier match demos automatically via Steam's Game Coordinator, parses them in depth, exposes the resulting data through a React web UI, and gates access via Steam OpenID sign-in restricted to a SteamID allow-list.

This change bootstraps the entire platform. There is no prior system to migrate from. Video highlight rendering and visibility-based aim micrometrics (Leetify's reaction-time / preaim / crosshair-placement family) are explicitly deferred to later changes.

## Goals / Non-Goals

**Goals:**

- Auto-fetch Premier matches for every registered friend within roughly one fetch interval of the match ending.
- Store every demo as the long-term source of truth; re-parsing is cheap and lets us add metrics later without re-fetching.
- Persist the full event surface awpy exposes (kills, damages, grenades, smokes, infernos, flashes, shots, footsteps, rounds, ticks) so any new derived metric can be computed without touching the demo again.
- Compute and serve the full HLTV-style and Leetify-style stat catalog (🟢 + 🟡 tiers): K/D/A, ADR, KAST, HLTV rating 2.1, clutches, opening duels, trades, multi-kills, util stats, smoke effectiveness, economy, per-map breakdowns, time-window rollups, synergy.
- Persist full per-grenade records with trajectories so the Map view can show smoke landings, molotov spreads, flash paths, etc.
- Detect notable moments as `highlight_candidates` rows that drive the feed teaser surface and "Open in CS2 at tick X" deep links.
- Authenticate friends via Steam OpenID 2.0 against an admin-managed SteamID allow-list.
- Run end-to-end locally via a single `docker-compose up` for development.
- Keep the surface small enough that a hobby developer can ship v1 over a few weekends.

**Non-Goals:**

- Video highlight rendering (no Windows worker, no cloud GPU, no `csdm video` integration). The detection layer is preserved so a future change can add a render-worker capability without re-architecting.
- Visibility-based aim micrometrics (reaction time, preaim quality, crosshair placement) — these require nav-mesh + visibility queries and are disproportionate effort for v1.
- Cheat detection or VAC enforcement features.
- Mobile-first UI; responsive desktop is the bar.
- Production deployment, observability, alerting, backup strategy, multi-tenancy. Local dev only.
- Public-facing landing/marketing. Login-walled from the front door.
- Non-Premier game modes (Faceit, ESEA, scrims). Premier-only for v1.

## Decisions

### D1. Parser: `awpy` + `demoparser2`

We use `awpy` (Python, built on `demoparser2`) as the primary demo parser, not `cs-demo-manager` (csdm) or `demoinfocs-golang`.

**Why:**
- `awpy` exposes the raw event surface as Polars/Pandas dataframes — every kill, damage event, grenade with trajectory, tick-level position. This is the broadest data ceiling available without writing our own Source 2 parser.
- csdm has a stable, opinionated schema; using it would cap us at akiver's chosen metrics and force a TypeScript/SQLite dependency for what is otherwise a Python service.
- `demoinfocs-golang` is faster but adds a Go service to the stack for a personal-scale workload where parse-time is not the bottleneck.

**Alternatives considered:** csdm CLI as engine (rejected — schema lock-in); `demoinfocs-golang` (rejected — language fragmentation); hand-roll on Source 2 protobuf (rejected — months of work).

### D2. Ingestion: hybrid Steam Web API + Node sidecar for the GC

Ingest happens in two stages and uses two different Valve interfaces:

1. **Share-code chain walk** — `GET https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1` with `(steamid, steamidkey=auth_code, knowncode=last_share_code)`. Pure HTTP using the admin's Steam Web API key, called from the Python ingest-worker. No Steam login required.
2. **Share-code → demo URL** — `globaloffensive.requestGame(share_code)` via the Node `gc-bridge` sidecar. The sidecar logs in as a throwaway Steam account, launches CS2 game presence, and talks GC. The Python ingest-worker reaches the sidecar over HTTP.

**Why this split:**
- The chain walk is a Web API endpoint Valve provides specifically for third-party stats sites; it doesn't require GC, just a Web API key. Using it directly avoids the entire Steam-login-and-GC-handshake dance for the (frequent) chain-walking step.
- The demo-URL resolution genuinely needs GC. Isolating that one concern in a dedicated Node service keeps the Steam-protocol fragility out of the Python codebase, and keeps Python's GC ecosystem (an abandoned `csgo==1.0.0` package, no maintained CS2 protobufs) out of our dependency tree.
- A throwaway Steam account isolates ban risk away from the admin's main Steam account. Per-account ban risk for "presence-spoof + share-code resolution" is well-trodden and documented as low — but the account is disposable either way.

**Alternatives considered:** all-GC ingestion via Python (rejected — D17, the Python GC ecosystem is dead); all-via-Node sidecar including chain walk (rejected — adds round-trips and no benefit, the Web API is the right tool for that step); user-driven manual demo upload (rejected — defeats the "auto-track" goal); third-party scraping (rejected — fragile and ToS-grey).

### D3. Match-fetch frequency and trigger model

A background loop polls each registered friend's match history every N minutes (default 5, admin-configurable). A first-class manual "Backfill" admin action triggers a separate one-shot pull of the last K days (configurable up to Valve's 30-day share-code window) for selected friends.

**Why:**
- 5 minutes is well under any sensible GC rate limit and gets new matches into the feed within ~5 minutes of completion.
- Separating "steady-state poll" from "backfill" lets us drive backfill at a different cadence (parallel, faster) without affecting the normal loop.
- Configurability lets the admin tune for safety (e.g., raise to 15 min if Steam ever rate-limits) without redeploying.

**Alternatives considered:** webhook from Steam (does not exist); irregular jitter (unnecessary at our volume); cron job (worse than an in-process loop because Steam connection is long-lived).

### D4. Data lake of `.dem` files

Every fetched demo is decompressed and stored on disk (or object storage in production), keyed by Steam match ID. Re-parsing is supported as a first-class admin action.

**Why:**
- Adding metrics later (e.g., the deferred 🔴 visibility-based metrics) requires re-running the parser. Without an archive, every new metric forces a re-fetch — but share codes expire after 30 days, so historical re-fetching is often impossible.
- Demos compress well; a Premier match is ~30 MB compressed (`.dem.bz2`) or ~120 MB raw. 200 matches/month × 5 friends, deduped, is roughly 20–30 GB/year on disk.
- Demo dedup by match ID handles 5-stack scenarios where each of 5 friends polls and returns the same match.

**Alternatives considered:** parse-and-discard (rejected — loses the ability to add metrics later); object storage from day one (deferred — local FS is simpler for v1 and the API can be swapped without code change).

### D5. Persist the full event surface AND derived stats

For each parsed match, both the raw event dataframes (kills, damages, grenades with trajectories, smokes, infernos, flashes, shots, footsteps, rounds, ticks-downsampled) and the derived per-player/per-round stats are written to Postgres. Tick-level positions are downsampled to 8 Hz (every 8th tick at 64 tickrate) for storage; full ticks are recovered by re-parsing the archived demo when needed.

**Why:**
- Storing only aggregates locks us into the current stat catalog forever; storing only raw ticks forces every query to re-parse.
- 8 Hz position snapshots are enough for heatmaps, distance-traveled, and most movement metrics. Tick-precise queries (reaction time, exact spray patterns) can be answered by re-parsing the demo for the specific tick window — which is fast (~seconds) and on-demand.
- This is the standard pattern Leetify and similar services use.

**Alternatives considered:** Timescale hypertables for tick data (deferred — vanilla Postgres + partition-by-match is enough at our scale); Parquet on disk (rejected — adds a query layer; Postgres handles our volume comfortably).

### D6. Highlight detection as plain Python functions

Each highlight type (ace, 3K/4K, 1vN clutch, ninja defuse, util-heavy round, wallbang multi-kill, etc.) is a function that consumes parsed events for one match and returns zero or more `highlight_candidate` rows. Each candidate has a `significance_score` used by the feed to surface the top moments per match.

**Why:**
- Rules are auditable, deterministic, and trivially testable with fixtures from real demos.
- The full set is ~15–20 functions, each ~20–60 lines of pandas/polars. Total surface is small enough to evolve over months.
- The same rule output drives both the feed teaser cards and the eventual render-worker queue in v2.

**Alternatives considered:** ML-based "interesting moment" detection (rejected — opaque, requires training data, no clear payoff for a 5-person dashboard); use csdm's built-in highlights (rejected — same schema lock-in as D1).

### D7. Auth via Steam OpenID 2.0 with an allow-list — scoped to write actions

Friends sign in via Steam's OpenID 2.0 endpoint. The callback yields a verified SteamID64. The SteamID allow-list (`players.is_friend = true`) gates only the **authenticated** routes: friend onboarding (`/onboarding`), per-friend credential editing (`/me`), and the admin panel (`/admin`). Read-only browsing of the feed, match details, player profiles, and leaderboard does NOT require authentication (see D16). The admin role is identified by `ADMIN_STEAMID` env var (or the first-registered friend during bootstrap).

**Why:**
- Steam OpenID is the standard "Sign in with Steam" mechanism; users don't need a new account.
- The protocol only exposes a SteamID — no email, no friends list, no game library. Minimal data surface, minimal privacy questions.
- Allow-listing by SteamID composes naturally with the friend-onboarding flow (admin marks SteamID → friend signs in → first-time setup screen captures auth codes).
- Scoping the allow-list to write actions matches the public-read model and keeps the strangers-can-browse path simple.

**Alternatives considered:** email/password auth (rejected — friction, no upside); Steam OpenID Connect (not officially supported by Valve); custom invite tokens (rejected — friends already have Steam identities we trust).

### D8. Single `players` table with `is_friend` flag

Every Steam ID encountered (whether registered or just spotted in a parsed match) lives in one `players` table. An `is_friend` boolean distinguishes the allow-listed friends from "context" players. Friends' auth codes live in a separate `player_credentials` table keyed by SteamID (1:1 with `players` rows where `is_friend = true`).

**Why:**
- The data model matches the user-stated semantic: "not every player we've seen is a friend; friends are an admin-marked subset."
- One table for player identity simplifies cached Steam profile lookups (display name, avatar, VAC status) regardless of friend status.
- Credentials in a separate table keep encrypted secrets out of the most-read table.

**Alternatives considered:** separate `players` and `friends` tables (rejected — duplication and join complexity); embed credentials in `players` (rejected — credentials are write-rare/read-rare and benefit from physical separation).

### D9. Encrypt auth codes at rest with Fernet

`player_credentials.auth_code_encrypted` and `latest_share_code_encrypted` are stored encrypted via `cryptography.fernet` with a key derived from a `SECRET_KEY` env var. Decryption happens only in the GC bot process at the moment of use.

**What the auth code is** (terminology, since it's easy to misread): the Premier "auth code" is a short permission token (format `AAAA-BBBBB-CCCC`) that the friend grabs from Steam Support at `help.steampowered.com/en/wizard/HelpWithGame/?appid=730` → "Manage my authentication codes" (requires Steam sign-in). The same page also displays the friend's latest share code, so onboarding can be completed without launching CS2. It is NOT a password, NOT a 2FA code, and grants no ability to act on Steam. It is the official consent token that lets a third party (us, in this case — same mechanism Leetify and csstats.gg use) read the friend's Premier match history via the Game Coordinator. Combined with the friend's latest share code, it lets us walk the share-code chain to discover new matches. The friend can regenerate it any time, which invalidates the previous value. (Historical note: this code used to be generated in-game under Watch → Your Matches → "Help me share matches with 3rd-party"; Valve moved it to Steam Support after CS2 launch and the in-game button is gone.)

**Why encrypt:**
- Auth codes are sensitive — anyone with one can pull that friend's Premier history forever (until regeneration). Not catastrophic, but worth defending.
- Fernet is a well-vetted symmetric scheme; key rotation is documented and supported.
- The decryption boundary is narrow (single Python process, two columns).
- In particular, because feed/profile reads are public (D16), the Postgres dataset will hold relatively few secrets. The auth codes are the single most sensitive thing in the DB and deserve at-rest encryption even though everything else is publicly served.

**Alternatives considered:** plaintext (rejected — defense-in-depth matters); HSM / cloud KMS (deferred — overkill for hobby scale, address in production deployment change).

### D10. FastAPI backend + Vite-bundled React frontend

The backend is FastAPI exposing JSON endpoints plus the OpenID callback. The frontend is a Vite-bundled React SPA built to static files, served either by FastAPI itself or by an nginx sidecar (decision deferred). React Router for client-side routing, `@tanstack/react-query` for server-state caching, `recharts` for charts.

**Why:**
- FastAPI sits naturally next to `awpy` (Python everywhere) and gives async I/O for the GC bot loop.
- Plain Vite + React keeps the frontend simple — no Next.js, no SSR (this is a private dashboard, not a public site).
- React Query handles the "feed list, match detail, profile" data-fetching pattern with caching and refetch-on-window-focus for free.

**Alternatives considered:** Next.js (rejected — SSR has no benefit for an authenticated SPA); Django (rejected — friction with `awpy`'s async/dataframe ergonomics); Go backend (rejected — language fragmentation, slower iteration).

### D11. Server-side session cookies (not JWT)

After Steam OpenID callback succeeds, the backend issues an opaque HTTP-only session cookie. The session row maps to SteamID and is invalidated on logout.

**Why:**
- Session revocation is trivial (delete the row).
- JWT brings refresh-token complexity for no benefit on a small private dashboard.

**Alternatives considered:** JWT (rejected — revocation complexity); long-lived cookie + manual rotation (rejected — adds a chore).

### D12. Match dedup by Steam match ID

The unique key for matches is the Steam match ID extracted from the demo header / share code. A demo is inserted exactly once even if multiple registered friends polled the same match.

**Why:**
- Premier matches have a stable, GC-issued ID. File hashes would also work but a corrupt re-fetch could double-store.
- Each `match_players` row joins one match to one player; this naturally captures the "Adam and Vitaly were both in this match" pattern.

**Alternatives considered:** dedup by content hash (rejected — match ID is more semantic); per-friend match copies (rejected — wasted disk + harder joins).

### D13. Friend filter on feed: AND semantics

The feed filter "show matches with [Adam, Vitaly]" returns matches that include **all** of the selected friends. Single-select narrows to one friend; multi-select narrows further — every selected friend must have been in the match. An empty selection shows every match.

**Why:**
- The intended use case is "show me our duo/trio sessions" — find matches the group played together. OR semantics is just a slightly-narrowed all-matches view, which the empty-filter case already gives us.
- AND makes the multi-select feel meaningfully different from no filter and from single-select.

**SQL shape:** `WHERE match_id IN (SELECT match_id FROM match_players WHERE steam_id IN (:ids) GROUP BY match_id HAVING COUNT(DISTINCT steam_id) = :n)`.

**Alternatives considered:** OR semantics (rejected — confirmed by user; less useful for this group); toggleable AND/OR (deferred — single-mode is simpler for v1 and can be added without DB changes).

### D14. Local dev via `docker-compose`; deployment deferred

A single `docker-compose.yml` brings up Postgres, the FastAPI backend (with hot-reload), and the Vite dev server. `.env.example` documents required env vars. Production deployment is intentionally out of scope and will be addressed in a separate change.

**Why:**
- Local-only scope keeps this change focused on the platform itself, not on hosting.
- `docker-compose` gives a one-command dev experience that mirrors the eventual production layout (Postgres + Python service + static frontend).

**Alternatives considered:** bare `pip` + local Postgres (rejected — setup friction); `make` targets without containers (rejected — version drift).

### D15. Friend alias optional, falls back to Steam display name

Admin can set an optional `alias` per friend; UI prefers alias over the cached Steam `display_name`. Players without an alias show their Steam name.

**Why:**
- Steam display names can be unstable, character-loaded, or culturally noisy. The friend group benefits from a stable nickname surface.
- Falling back to Steam display name means the alias is purely a quality-of-life feature, not required for the system to work.

### D17. Multi-service Python: api / ingest-worker / parser-worker

The Python codebase under `backend/` is deployed as **three** docker-compose
services, all sharing the same image (`clownify-py`) but with different
entrypoints:

* `api` — FastAPI under uvicorn. Serves HTTP only, never does CPU work or
  background polling.
* `ingest-worker` — runs the steady-state Steam Web API poll loop + demo
  downloads. Async, I/O-bound.
* `parser-worker` — claims `matches.analysis_status='pending'` rows via
  `SELECT ... FOR UPDATE SKIP LOCKED`, runs awpy parsing, writes events +
  stats + highlights. CPU-bound. Stub at the end of chunk 4; real
  implementation in chunk 5.

The job queue between ingest-worker and parser-worker is **Postgres itself**
— specifically the `matches.analysis_status` column queried with
`FOR UPDATE SKIP LOCKED`. No Redis, no RabbitMQ.

**Why split into three processes:**

* awpy parsing is 5–15 seconds of CPU per Premier match. In a single-process
  layout, every parse would freeze the HTTP API for that whole window.
  asyncio's `to_thread` helps slightly (awpy's Rust core releases the GIL)
  but pure-Python stat computation still holds the GIL.
* Backfill is the pathological case: a 30-day backfill across 5 friends is
  ~750 matches × ~10 s ≈ 2 hours of API freezes if parsing lived inside the
  API process.
* Three processes cost essentially nothing in compose / memory (~50 MB
  extra each), and isolate the volatile CPU work cleanly.
* The architecture cost to set this up now is small (~30 minutes of glue)
  while the codebase is small; retrofitting after chunk 5 lands parsing
  would be much more invasive.

**Why Postgres as the queue (not Redis/RabbitMQ):**

* We already have Postgres; adding Redis adds deps + ops surface for no
  benefit at our scale (5 friends, ~25 matches/day, 1 parser worker).
* `SELECT ... FOR UPDATE SKIP LOCKED` was designed for exactly this pattern
  and is well-trodden.
* If we ever outgrow it, swapping in a real queue is a localised change
  inside parser-worker.

**Alternatives considered:**

* Single-process `uvicorn` with parsing in a `ProcessPoolExecutor`
  (rejected — solves CPU isolation but couples the parser lifecycle to the
  API; lifecycle bugs ripple between concerns).
* `gunicorn` with multiple worker processes (rejected — gunicorn workers
  duplicate the HTTP serving, not the background work).
* `Celery` (rejected — wildly overkill for our scale and introduces a Redis
  or RabbitMQ dependency).

### D18. Migrations via a dedicated one-shot compose service

A `migrate` service in docker-compose runs `alembic upgrade head` and exits.
The api, ingest-worker, and parser-worker services depend on it via
`condition: service_completed_successfully`, so workers never start against
a stale schema.

`alembic upgrade head` is idempotent — on subsequent `make up`s after the
first, the migrate service runs, finds no pending migrations, and exits
cleanly in milliseconds. There is no startup cost on warm runs.

**Why a dedicated service:**

* No worker "owns" migrations — clean separation of concerns.
* Idempotent and explicit; clear failure mode if migrations break (the
  migrate service exits non-zero and dependent services never start, with
  visible logs).
* When we eventually scale workers, no race between concurrent
  `alembic upgrade head` calls.

**Alternatives considered:**

* API runs migrations on its own startup (rejected — couples migrations to
  one specific service; multiple api replicas would race).
* Manual `make migrate` between deploys (rejected — easy to forget, ugly
  in CI/prod-like flows).

**Migration generation discipline:**

* `make migration name=X` defaults to `--autogenerate`. Always review the
  generated SQL — Alembic misses indexes on JSONB columns, custom
  server_default conversions, etc.
* `make migration-blank name=X` produces an empty revision for data
  migrations or complex changes autogenerate can't see.
* Migrations are immutable once landed.

### D16. Public read access, authenticated writes

Read-only routes — feed, match detail (all tabs), players list, individual player profiles, and leaderboard — SHALL be accessible without authentication. Authentication via Steam OpenID (D7) is required only for write actions: friend onboarding (`/onboarding`), per-friend credential editing (`/me`), and the admin panel (`/admin`).

**Why:**
- The data we're surfacing (Premier match stats, opponents' SteamIDs, demo replays) is already publicly accessible through the original demo files and Steam profiles. The dashboard doesn't expose anything new; it just presents existing data more usefully.
- Making the feed shareable on Discord without a login wall matches the actual social usage pattern for a friend-group stats site.
- Encrypted auth codes (D9) never appear in any public response; the only authenticated mutations are credential management and admin actions, both of which remain gated.
- Default `robots.txt: Disallow: /` ships with the project so the site is not indexed by default; admins can lift it if they want.

**Privacy considerations explicitly accepted:**
- Friends' Steam IDs and gameplay stats become Googleable if `robots.txt` is lifted.
- Non-friend opponents' Steam profile snippets (display name, avatar) are exposed via our cached `players` table — these are already public on Steam itself.

**Alternatives considered:**
- Fully login-walled (rejected — confirmed by user; high friction for sharing).
- Only feed page public, all detail views gated (rejected — incoherent: teasers expose info the detail page hides).
- Public feed + match detail, but gate leaderboard / profiles (rejected — split is artificial).

### D19. clownify design system: tokens, primitives, sidebar shell

After the v1 frontend (chunk 7) was assembled around a stub stylesheet, we adopted a full clownify design-system kit (`~/Downloads/clownify Design System`) defining tokens, primitives, and reference screens. The frontend SHALL be refactored to consume that system as the canonical visual language, rather than carrying a one-off stylesheet.

**What we adopted:**
- Token file `src/design-tokens.css` (ported from the kit's `colors_and_type.css`): warm-tinted ink palette on `#0B0B0E` canvas, single orange accent `#FF7A1A`, semantic data colors (green/red/yellow/blue) reserved exclusively for stats / chips / deltas, Geist Sans + Geist Mono w/ tabular nums, full spacing/radius/motion scales.
- Layout: fixed 240 px sidebar (three primary nav items + squad footer) plus 56 px sticky topbar (crumbs + search + refresh + bell + admin button + user chip). The legacy flat top-nav `NavBar` is removed.
- Primitives under `src/components/ui/`: `Icon`, `Button`, `Chip`, `Avatar`, `Card`, `CardLabel`, `Kpi`, `Sparkline`, `SectionHeader`. Used by every screen.
- Hairlines, not shadows. Box-shadows allowed only on overlays (popovers, modals).
- All numerics rendered in mono with tabular-nums; signed deltas everywhere.

**Why:**
- The kit is a coherent visual language with documented copy voice, motion curves, and elevation rules — building from it is cheaper than incrementally drifting the v1 stylesheet toward something that looks intentional.
- A single token stylesheet means restyling (e.g. light mode, theme tweaks) becomes a token swap rather than a sweep across every component.
- The primitive set already encodes the "monochrome at a glance, mono numbers, hairlines" rules — using the primitives prevents new code from quietly drifting back into the wrong patterns.

**What stays the same:**
- React Router routes, React Query hooks, and the API contract are untouched. The redesign is presentation-only; backend integration does not churn.
- The mockup's mock data shape (`m.roster`, `m.perf[id]`, `m.eloDelta`, `m.clownOfMatch`) is NOT what the real `/api/feed` and `/api/players/:id` endpoints return. Where the mockup references fields the API doesn't expose (mode label, ELO delta, clown-of-match), the field is dropped or shown as `—` rather than forcing a backend change.

**Alternatives considered:**
- Incremental restyle of `styles.css` (rejected — token-soup; never lands at a coherent design).
- Adopt Tailwind / shadcn (rejected — adds a build-system dependency and the kit's "terminal" aesthetic doesn't match shadcn defaults; staying CSS-token-driven keeps the bundle small per the original tasks.md 7.17).
- Ship the rebuild as a separate openspec change (rejected by user — keep it under `bootstrap-clownify` since v1 hasn't shipped to production yet).

## Risks / Trade-offs

- **Steam GC bot account ban risk** → Mitigation: throwaway-only; never reuses the admin's main account; 5-minute poll cadence is well below any documented rate limit; the worst case is "we re-make the throwaway in 5 minutes."
- **Auth code leakage from DB compromise** → Mitigation: Fernet-encrypted at rest; `SECRET_KEY` not in the database; per-friend recovery only requires the friend re-issuing a new auth code in CS2 settings (Valve provides a "regenerate" path).
- **`awpy` / `demoparser2` schema drift across versions** → Mitigation: pin versions in `requirements.txt`; integration test fixture against a known-good demo file in CI.
- **Premier share-code 30-day expiry** → Mitigation: the 5-minute poll catches every match well within the window; backfill UI advertises the 30-day ceiling so the admin sets realistic expectations.
- **Demo disk growth** → Mitigation: store `.dem.bz2` compressed (~30 MB/match); a 5-friend group accumulates ~20–30 GB/year. If this becomes painful, swap the storage backend (deferred — local FS for v1).
- **Steam OpenID being a 2007-era protocol** → Mitigation: still production-supported by Valve and used by every Steam-integrated web service; no signs of deprecation. Risk is low and easily detected via the OpenID library's signature verification failing.
- **`is_friend = true` deletions break historical UI** → Mitigation: admin "unmark" sets `is_friend = false` but never deletes; historical matches still resolve player names.
- **`awpy`'s tick downsampling assumption** → Mitigation: full raw demos are archived; re-parse can produce full-tick data for any specific match on demand. Storage strategy is a query-side optimization, not a data-loss decision.
- **Race between multiple friend-polls hitting the same match** → Mitigation: Postgres `INSERT ... ON CONFLICT DO NOTHING` against `matches.steam_match_id`; first writer wins, subsequent inserts no-op.

## Migration Plan

Not applicable — greenfield. The "bootstrap" step is simply:

1. Clone the repository.
2. Copy `.env.example` to `.env` and fill in: `ADMIN_STEAMID`, `STEAM_WEB_API_KEY`, `STEAM_BOT_USERNAME`, `STEAM_BOT_PASSWORD`, `STEAM_BOT_SHARED_SECRET`, `SECRET_KEY`, `APP_BASE_URL`.
3. `docker-compose up --build`.
4. `docker-compose run backend alembic upgrade head` (or autoexec on boot).
5. Sign in as admin via Steam OpenID; the system recognises `ADMIN_STEAMID`.
6. In Admin → Add Player, paste each friend's SteamID; each friend signs in, pastes their codes, and gets activated.

Rollback: drop the database, remove the demo archive directory. No external state to clean up beyond the throwaway Steam account (which can simply be abandoned).

## Open Questions

- **Premier rank extraction**: the rank delta is in the demo header for Premier matches but the exact field name has shifted across CS2 updates. We'll discover this during demo-fixture testing and document it in `match-analysis` spec acceptance.
- **Friend visibility scope**: can a friend see another friend's individual profile in full detail, or only aggregate group views? Default assumption: yes, all friends see each other's full profiles, since they're a tight group and the data is shared experience. Revisit if any friend objects.
- **Steam bot 2FA bootstrapping**: the first time the GC bot starts, it needs the shared TOTP secret extracted from a one-time Steam Mobile Authenticator setup. We'll document the `steamguard-cli` flow as a one-time admin task in the README; no code change captures this.
- **Cached profile staleness**: how often to refresh Steam profile data (display name, avatar, VAC status)? Default plan: refresh on every login + lazily on access if older than 24h. Revisit if API quota becomes a concern.
