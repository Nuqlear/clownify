## Why

A small group of friends plays CS2 Premier together and wants a self-hosted, Leetify-style dashboard to track their matches, performance, and notable moments — without depending on third-party services, paying subscriptions, or exposing their gameplay data to anyone outside the group. Existing third-party services (Leetify, scope.gg, csstats.gg) are cloud-only and not self-hostable; existing self-hostable tooling (cs-demo-manager) is a single-user desktop app, not a multi-user group dashboard. This change bootstraps the platform: ingest Premier matches automatically, parse them for maximum-depth stats, surface them on a multi-user web dashboard, and lay the groundwork for video highlight rendering in a later change.

## What Changes

- Auto-ingest Premier matches via Steam Game Coordinator using each friend's auth code + share code chain.
- Store every demo file as the authoritative data lake; re-parsing is cheap and supports future metrics without re-fetching.
- Parse every fetched demo with `awpy`/`demoparser2` and persist the full event surface (kills, damages, grenades, smokes, infernos, flashes, shots, footsteps, rounds, ticks).
- Compute the full HLTV-style + Leetify-style stat catalog (everything in the 🟢 + 🟡 tiers) on top of the persisted events.
- Detect notable moments (aces, multi-kills, 1vN clutches, ninja defuses, util-heavy rounds, etc.) as `highlight_candidates` rows that drive both the feed teaser surface and "Open in CS2 at tick X" deep links.
- Public browsing of feed, match detail, player profiles, and leaderboard — no login required to read.
- Steam OpenID 2.0 sign-in is required only for write actions: friend onboarding, friend-credentials editing, and the admin panel.
- The SteamID allow-list (admin-managed) gates only the authenticated endpoints; non-allow-listed signed-in users land on an "ask the admin" page and have no write access.
- Onboarding is self-serve once the admin marks a SteamID as a friend: the friend signs in with Steam and pastes their own Premier auth code + last share code.
- React + Vite web UI with: feed (every match including any registered friend), match detail with multiple views (Highlights / Timeline / Map / Rounds / Kills / Nades), player profile, leaderboard, and admin panel.
- Local development is a single `docker-compose up` (Postgres + FastAPI + Vite dev server); production deployment is explicitly out of scope for this change and will be addressed separately.
- Visibility-based aim micrometrics (reaction time, preaim quality, crosshair placement — the 🔴 tier) and any video highlight rendering are explicitly deferred.

## Capabilities

### New Capabilities
- `match-ingest`: Polls the Steam Game Coordinator for each registered friend's match history using a throwaway Steam bot account; resolves new share codes to demo URLs; downloads, decompresses, and archives `.dem` files; supports admin-triggered backfill.
- `match-analysis`: Parses archived demos with `awpy`; persists the full event surface; computes per-player, per-round, and per-grenade stats; detects highlight candidates; cached Steam profile lookups for non-friend players seen in matches.
- `auth-and-friends`: Steam OpenID 2.0 sign-in; admin vs player roles; SteamID allow-list as the friend registry; encrypted per-player auth-code storage; optional admin-set aliases.
- `web-ui`: FastAPI backend exposing the read API and admin endpoints; Vite + React frontend implementing Feed, Match detail (multi-tab), Player profile, Leaderboard, and Admin pages; session-cookie auth bound to the Steam OpenID flow.

### Modified Capabilities

_None — greenfield project._

## Impact

- **Repository**: greenfield. This proposal seeds the initial codebase layout (`backend/`, `frontend/`, `docker-compose.yml`, `.env.example`).
- **External dependencies**:
  - Throwaway Steam account for the GC polling bot (free to create; never used for gameplay).
  - Steam Web API key (free, tied to admin Steam account) for `GetPlayerSummaries`.
  - Admin Steam account (used only for Steam Web API key registration and identity).
- **Python libraries**: `awpy`, `demoparser2`, `fastapi`, `uvicorn`, `sqlalchemy`, `psycopg`, `alembic`, a Steam bot library (e.g. `ValvePython/steam` or `python-csgo`), `python-openid`/`python3-openid` (or hand-rolled OpenID 2.0).
- **JavaScript libraries**: `react`, `react-router-dom`, `@tanstack/react-query`, `recharts`, optional `leaflet`/`react-leaflet` for the map view.
- **Database**: a fresh Postgres instance; no migration from prior systems.
- **No user-facing systems are affected** — there is no prior system.
- **Production deployment is out of scope** for this change; only local development via `docker-compose` is in scope.
- **Deferred to later changes**: visibility-based aim micrometrics (🔴), video highlight rendering, production hosting/observability, mobile UI, video-share embedding.
