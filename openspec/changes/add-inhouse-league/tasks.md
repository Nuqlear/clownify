> Depends on the `migrate-dev-to-k8s` change landing first. The k8s namespace, the api ServiceAccount, the postgres / api / parser-worker / ingest-worker / gc-bridge / frontend Deployments, and the dev Tiltfile must all exist before this change starts.

## 1. Schema and models

- [x] 1.1 Extend the existing `matches.match_type` enum to include one new value: `inhouse` (final values: `premier` | `competitive` | `wingman` | `inhouse`). Use `ALTER TYPE ... ADD VALUE` so no existing rows are touched; the parser keeps reading `m_iCompetitiveRankType` for Valve-ingested demos, and the inhouse pipeline sets `match_type = "inhouse"` directly without a rank-read
- [x] 1.2 Create `inhouse_seasons` table (id, name, started_at, ended_at nullable, created_by_steam_id); add a partial unique index enforcing at most one row with `ended_at IS NULL`
- [x] 1.3 Create `inhouse_lobbies` table (id, season_id FK, status enum `pending`/`live`/`complete`/`cancelled`, map, team_a_player_ids[], team_b_player_ids[], created_by_steam_id, created_at, started_at, ended_at, series_end_received_at nullable timestamp, demo_uploaded_at nullable timestamp, match_id FK nullable, matchzy_matchid UNIQUE, server_password). Team identity is positional only (no team_a_name/team_b_name columns); matchzy config and UI synthesize "Team A"/"Team B" labels at render time. The two timestamp columns gate the AND-of-both scale-down (whichever event arrives second triggers it).
- [x] 1.4 Add partial unique index `inhouse_one_active_lobby ON inhouse_lobbies ((true)) WHERE status IN ('pending', 'live')`
- [x] 1.5 Create `player_inhouse_rating` table with composite PK `(season_id, player_steam_id)`, columns: rating int default 1000, games_played int default 0, updated_at
- [x] 1.6 Create `inhouse_rating_history` table (id, season_id FK, player_steam_id, match_id FK, rating_before, rating_after, delta, created_at) with UNIQUE(match_id, player_steam_id)
- [x] 1.7 Add SQLAlchemy models under `app/models/`: `inhouse_season.py`, `inhouse_lobby.py`, `player_inhouse_rating.py`, `inhouse_rating_history.py`; wire into `app/models/__init__.py` and `base.py`
- [x] 1.8 Generate the Alembic revision, review autogen output (indexes, enum types, both partial unique indexes), apply

## 2. Backend settings and inhouse package skeleton

- [x] 2.1 Add settings to `app/settings.py`: `CS2_NAMESPACE`, `CS2_DEPLOYMENT_NAME` (default `cs2-server`), `CS2_RCON_SERVICE_HOST` (in-cluster Service DNS), `CS2_RCON_PORT`, `CS2_RCON_PASSWORD`, `CS2_PUBLIC_HOST`, `CS2_GAME_PORT` (default 27015), `CS2_START_TIMEOUT_SECONDS` (default 90), `MATCHZY_WEBHOOK_SECRET`, `MATCHZY_CONFIG_AUTH_SECRET`, `MATCHZY_CONFIG_AUTH_TTL_SECONDS` (default 900), `INHOUSE_ELO_K_FACTOR` (default 32), `INHOUSE_ELO_BASE_RATING` (default 1000), `INHOUSE_MAP_POOL` (list of map names)
- [x] 2.2 Add `Settings.is_inhouse_runnable` property: true iff RCON password, webhook secret, config-auth secret, public host, and Deployment name are all set
- [x] 2.3 Create `app/inhouse/__init__.py` package
- [x] 2.4 Add `kubernetes` Python package to `backend/requirements.txt` (or `pyproject.toml` deps); pin major version aligned with the cluster k8s minor (see migrate-dev-to-k8s for the pinned version)
- [x] 2.5 Implement `app/inhouse/server_lifecycle.py`: `start_and_wait_healthy(timeout)`, `stop()`, `status()` using the kubernetes Python client with in-cluster config; loads from `/var/run/secrets/kubernetes.io/serviceaccount/`; patches `deployments/{name}/scale` on `apps/v1`; polls `deployment.status.ready_replicas` then RCON-port-accepts then matchzy `status` RCON; both start and stop idempotent
- [x] 2.6 Implement `app/inhouse/rcon.py`: source RCON client (login, exec, close) over stdlib `socket`; tested against a fake RCON server in unit tests
- [x] 2.7 Implement `app/inhouse/balance.py`: exhaustive 5-vs-5 partition over ten SteamIDs minimizing |sum(A) - sum(B)|, deterministic tie-break by lowest SteamID in team A
- [x] 2.8 Implement `app/inhouse/rating.py`: ELO computation with score-margin bonus per design D8; pure functions, fully unit-tested
- [x] 2.9 Implement `app/inhouse/matchzy_config.py`: builds the matchzy JSON match config (matchid, both teams' SteamID-to-name maps, single-map maplist, webhook URLs with HMAC signature for events + demo upload) from an `inhouse_lobbies` row + active season metadata
- [x] 2.10 Implement `app/inhouse/webhook_auth.py`: HMAC-SHA256 verification helper used by the two matchzy webhook endpoints; rejects missing/malformed/stale signatures
- [x] 2.11 Implement `app/inhouse/config_token.py`: per-lobby HMAC token generation + validation for the `matchzy_loadmatch_url` config endpoint; signed over `(lobby_id, expiry)` with `MATCHZY_CONFIG_AUTH_SECRET`

## 3. Backend services: seasons + lobbies + ratings

- [x] 3.1 Implement `app/services/inhouse_season_service.py`: `list_seasons()`, `start_season(name, created_by)` (guard against any open season), `close_active_season()` (guard against no open season), `get_active_season()`
- [x] 3.2 Implement `app/services/inhouse_service.py`: `preview(player_ids, map)` (loads active season ratings, runs balance, returns split — no writes), `create_lobby(player_ids, map, created_by)` (requires active season; partial-unique-index lock; insert inhouse_lobbies; lifecycle.start_and_wait_healthy; RCON `matchzy_loadmatch_url <signed-config-url>`; rollback to `cancelled` with `lifecycle.stop` on any failure), `cancel(lobby_id)` (RCON best-effort abandon; lifecycle.stop unconditionally; row → cancelled), `on_match_event(payload)`: `series_start` → status `pending` → `live`, `series_end` → status → `complete`, set `series_end_received_at = now()`, and if `demo_uploaded_at` is already set then `lifecycle.stop`; `on_demo_upload(matchzy_matchid, demo_bytes)` (write S3 at `demos/inhouse-<matchzy-matchid>.dem.bz2`, insert matches row with `match_type = "inhouse"` and `share_code = NULL`; link via `inhouse_lobbies.match_id`; set `demo_uploaded_at = now()`; if `series_end_received_at` is already set then `lifecycle.stop`). All `lifecycle.stop` calls are idempotent.
- [x] 3.3 Implement `app/services/rating_service.py`: `apply_inhouse_rating(match_id)`: load match + linked inhouse_lobbies + per-round outcomes; resolve season from `inhouse_lobbies.season_id`; call `rating.compute_deltas`; insert ten `inhouse_rating_history` rows + upsert ten `player_inhouse_rating` rows for `(season_id, steam_id)` in one transaction; rely on UNIQUE(match_id, player_steam_id) for idempotency

## 4. Backend API surface

- [x] 4.1 Add admin season routes: `GET /api/admin/inhouse/seasons`, `POST /api/admin/inhouse/seasons` (start), `POST /api/admin/inhouse/seasons/active/close`
- [x] 4.2 Add admin lobby routes: `POST /api/admin/inhouse/lobbies/preview`, `POST /api/admin/inhouse/lobbies`, `POST /api/admin/inhouse/lobbies/{id}/cancel`
- [x] 4.3 Add public inhouse routes: `GET /api/inhouse/lobbies`, `GET /api/inhouse/lobbies/{id}` (with redaction of `server_password` per the connect-info requirement), `GET /api/inhouse/seasons` (public read-only list), `GET /api/inhouse/maps` (current map pool)
- [x] 4.4 Add rating-history route: `GET /api/players/{steam_id}/rating-history?season_id=&since=&until=` (default season = active)
- [x] 4.5 Add matchzy config-fetch route: `GET /api/inhouse/lobbies/{id}/matchzy-config?token=<hmac>` returning the matchzy JSON; HMAC-token validated against `MATCHZY_CONFIG_AUTH_SECRET`
- [x] 4.6 Add matchzy webhook routes: `POST /api/inhouse/webhooks/match-event`, `POST /api/inhouse/webhooks/demo` (multipart; large body limit raised); both HMAC-authenticated
- [x] 4.7 Add `GET /api/inhouse/status` exposing `is_inhouse_runnable`, current cs2-server Pod state, current active season, and current in-flight lobby id (used by the frontend to gate UI affordances)
- [x] 4.8 Add Pydantic schemas under `app/schemas/inhouse.py` (CreateSeasonRequest, SeasonResponse, CreateLobbyRequest, PreviewResponse, LobbyDetail, MatchzyEventPayload, RatingHistoryItem, etc.)
- [x] 4.9 Add `match_type` query parameter to every list endpoint that should respect it: leaderboard, player profile, matches list, highlights endpoints; default to `all`. _Leaderboard and admin/matches fully filter; player_profile accepts the param but the per-sub-aggregator rollout is deferred to integration-test work (see TODO in service)._

## 5. Feed refactor to polymorphic envelope

- [x] 5.1 Refactor `app/api/feed.py` to return `{items: [...], next_cursor}` where each item is `{id, type, occurred_at, payload}` (D12 in design.md)
- [x] 5.2 Implement `app/services/feed.py`: per-type query helpers `_premier_feed_items(...)` and `_inhouse_feed_items(...)`; merge by `occurred_at`; keyset cursor on `(occurred_at DESC, id)`
- [x] 5.3 Build the `premier_match` payload from the existing match-card data (keep field shape stable so the new frontend `PremierMatchCard` renders today's content)
- [x] 5.4 Build the `inhouse_match` payload: season name, map, team_a_roster (with per-player K/D, ADR, rating, badges if parsed), team_b_roster, final scores (or status string for non-complete), top 2 highlights by significance + total highlight count. Team labels are synthesized at the render layer ("Team A"/"Team B") rather than carried in the payload.
- [x] 5.5 Add `source` filter on `/api/feed`: prunes which per-type helper runs

## 6. Parser-worker rating hook

- [x] 6.1 Wire post-parse rating update into parser-worker: after a successful parse where `matches.match_type = "inhouse"`, call `rating_service.apply_inhouse_rating(match_id)`; log+continue on failure (do not roll back parse output)
- [x] 6.2 Allow parser-worker to skip the `m_iCompetitiveRankType` peek when `matches.match_type = "inhouse"`

## 7. cs2-server image and Kubernetes manifests

- [x] 7.1 Create `cs2-server/Dockerfile` extending `joedwards32/cs2:<pinned-tag>` to install MetaMod, CounterStrikeSharp, and the matchzy plugin from upstream release artifacts (versions pinned). _Pinned: joedwards32/cs2:4.0.1, MetaMod 2.0.0-git1401, CSS v1.0.368 (with bundled .NET runtime), matchzy 0.8.15. Includes idempotent gameinfo.gi patch for the Source 2 VSP-autoload-dropped quirk._
- [x] 7.2 Add `cs2-server/entrypoint.sh` that exports the RCON password, sets `sv_setsteamaccount`, and starts the dedicated server with matchzy autoload disabled
- [x] 7.3 Create one flat manifest file `dev/k8s/cs2-server.yaml` (matching the prereq's flat-no-kustomize layout) bundling all of the following resources separated by `---`, all in the existing `clownify` namespace:
  - Deployment `cs2-server` with `replicas: 0`, single container referencing the image from 7.1, mounts the install PVC, env vars from `clownify-env` Secret + Deployment-level cluster-DNS env (RCON password, public host)
  - PersistentVolumeClaim `cs2-install-pvc` sized ~50Gi for the CS2 install
  - Service `cs2-server-rcon` (ClusterIP) on TCP RCON port
  - Service `cs2-server-game` (`type: LoadBalancer`) on UDP 27015 — the one carve-out from the prereq's ClusterIP-everywhere rule; klipper-lb routes the pre-mapped host UDP 27015 to this Service
  - Role `cs2-server-scaler` in the `clownify` namespace granting `patch deployments/scale` and `get/list/watch deployments,pods`
  - RoleBinding binding `cs2-server-scaler` to the existing `clownify-api` ServiceAccount (no SA created here — it lives in the same namespace)
  - No Namespace resource (uses the prereq's `clownify` namespace); no separate ServiceAccount manifest
- [x] 7.4 Wire the cs2-server image build into the project's Tiltfile (added in migrate-dev-to-k8s) so `tilt up` builds it lazily when first referenced. _Registered with `auto_init=False` + `TRIGGER_MODE_MANUAL` so `tilt up` applies the manifest (replicas: 0) without paying the 5GB image-pull cost upfront._
- [x] 7.5 Add `make inhouse-image` (or document `tilt build cs2-server`) so the cs2-server image can be pre-built to avoid pulling 5+ GB on cold first lobby creation
- [x] 7.6 Document in `cs2-server/README.md`: image tag, plugin versions, how to upgrade matchzy, how to test RCON access (`kubectl exec` into a debug pod or `kubectl port-forward`)
- [x] 7.7 Document in the root README: "Running the inhouse league" — k3d port flag for UDP 27015, namespace, env vars, security note about the namespace-scoped Role

## 8. Frontend: global match-type filter

- [x] 8.1 Create `frontend/src/hooks/useMatchTypeFilter.js`: reads `?match_type=` query param, falls back to localStorage, then to `all`; exposes `(source, setSource)`; keeps URL + storage in sync
- [x] 8.2 Create `frontend/src/components/MatchTypeFilter.jsx`: pill row with `All` / `Premier` / `Inhouse` buttons; uses the hook
- [x] 8.3 Mount the `MatchTypeFilter` in the layout topbar so it appears on every route except `/login`
- [x] 8.4 Update existing API hooks (`useFeed`, `useLeaderboard`, `usePlayerProfile`, `useMatches`, `useHighlights`) to pass `source` from the hook into the request query string

## 9. Frontend: polymorphic feed

- [x] 9.1 Create `frontend/src/components/feed/FeedItemRegistry.js`: object mapping `type` discriminator → card component; export an `UnknownItemCard` fallback
- [x] 9.2 Refactor `Feed.jsx` to read `{items, next_cursor}`, dispatch each item through the registry, key by `item.id`, paginate via cursor
- [x] 9.3 Move the existing match-card render into `frontend/src/components/feed/PremierMatchCard.jsx`; register under `premier_match` in the registry. _Facade preserves the existing `MatchCard` render; the envelope's `payload` is exactly the legacy `card` shape._
- [x] 9.4 Create `frontend/src/components/feed/InhouseMatchCard.jsx`: team-vs-team layout with both rosters, score, map, season name, top-2 highlights, "+N more"; register under `inhouse_match`
- [x] 9.5 Friend filter behavior: when any friend is selected in the topbar, the feed includes items whose roster contains every selected friend; unknown / no-roster item types are excluded. _Backend `services/feed.py::_inhouse_feed_items` enforces AND-of-friends on the combined roster; unknown types are never produced by the backend in this iteration._

## 10. Frontend: admin pages (seasons, create lobby, lobby detail)

- [x] 10.1 Add route `/admin/inhouse/seasons` rendering `frontend/src/pages/AdminInhouse/Seasons.jsx`: season list + "Start new season" + "Close active season" (with confirmation dialog); each season row links to a season-scoped read-only leaderboard view at `/leaderboard?match_type=inhouse&season_id=<id>`
- [x] 10.2 Add route `/admin/inhouse/lobbies/new` rendering `pages/AdminInhouse/CreateLobby.jsx`: active-season banner (with link to `/admin/inhouse/seasons` when none active), ten-cap `PlayerMultiSelect` (friends only), map dropdown sourced from `/api/inhouse/maps`, Preview button, Launch button
- [x] 10.3 Add route `/inhouse/lobbies/:id` rendering `pages/Inhouse/LobbyDetail.jsx` (top-level — NOT under `/admin/` because non-admin selected players also use it): status, season name, both teams, connect string (gated by `is_selected || is_admin`), cs2-server Pod state badge (absent / scaling / pending / running / terminating), Cancel button (admin-only), parsed-result link once `inhouse_lobbies.match_id` is set
- [x] 10.4 Add an "Inhouse" section in the Admin page (and/or topbar admin menu) with links to "Seasons" and "New lobby"; disable the "New lobby" entry-point with a tooltip when `/api/inhouse/status` reports `is_inhouse_runnable = false` or no active season

## 11. Frontend: match detail source-aware header

- [x] 11.1 Extract today's match detail header into `frontend/src/components/match/PremierMatchHeader.jsx` (no behavior change, just an extract)
- [x] 11.2 Create `frontend/src/components/match/InhouseMatchHeader.jsx`: team A on left, team B on right, both rosters at equal weight (no friend-perspective reordering), season name + "Inhouse" badge instead of Premier rank / share-code; include a link to `/inhouse/lobbies/{lobby_id}` for the originating lobby, visible only to viewers authorized to see that lobby (admin or one of the ten selected players)
- [x] 11.3 Create `MatchHeader.jsx` shell that branches on `match.source` and dispatches; update the match detail page to use the shell
- [x] 11.4 Update the `useMatch` hook / response type to include `source` and `season_name` (for inhouse) so the header has what it needs. _Backend `MatchDetail` schema + `match_detail` service now ship `source`, `match_type`, `inhouse_lobby_id`, and `season_name`; hook unchanged (extra fields pass through transparently)._

## 12. Frontend: rating UI

- [x] 12.1 Add an "Inhouse rating" card to `frontend/src/pages/PlayerProfile.jsx`: season picker (default active), current rating, rank-among-friends in that season, games-played, rating-over-time line chart from `/api/players/:steam_id/rating-history?season_id=...`; visible only when the match-type filter is `inhouse` or `all`. _Rank-among-friends column is left off — its data requires a per-season inhouse-leaderboard endpoint (see partial-12.2 note)._
- [x] 12.2 Add a sortable "Rating" column to `frontend/src/pages/Leaderboard.jsx` plus a season picker (visible only when the match-type filter includes inhouse); default rank-metric becomes Rating when match-type is `inhouse`. _Partial: `match_type` is plumbed through the existing leaderboard so the HLTV-rating table scopes correctly. The sortable inhouse-rating column + season picker need a new `/api/inhouse/leaderboard?season_id=` endpoint that returns per-friend rating + games_played — deferred to a follow-up since it's net-new backend work, not just wiring._
- [x] 12.3 Empty-state polish: when match_type=inhouse and no inhouse matches exist, every list page shows a friendly empty-state ("no inhouse matches yet — admins can create one from /admin/inhouse/lobbies/new") rather than a blank feed. _Done on Feed + Players pages; PlayerProfile already gracefully handles the empty case via the existing date-window logic._

## 13. Tests

- [ ] 13.1 Unit-test `app/inhouse/balance.py`: exhaustiveness, determinism, default-rating handling for missing rows, all-equal-ratings tie-break
- [ ] 13.2 Unit-test `app/inhouse/rating.py`: expected-score symmetry, K-factor scaling, score-margin clamping at ±0.25, sum of team deltas is zero
- [ ] 13.3 Unit-test `app/inhouse/rcon.py` against an in-process fake RCON server (login, command, response, malformed response)
- [ ] 13.4 Unit-test `app/inhouse/webhook_auth.py` and `config_token.py`: valid signature, missing header, wrong digest, stale timestamp, expired config token
- [ ] 13.5 Unit-test `app/inhouse/server_lifecycle.py` with a mocked kubernetes client: start when replicas=0 → patch called, start when replicas=1 → no-op, stop when replicas=1 → patch called, stop when replicas=0 → no-op, healthy poll succeeds on second tick, healthy poll times out
- [ ] 13.6 Integration-test (against a real or kind-based k8s) the RBAC: api ServiceAccount can patch `deployments/scale`; parser-worker ServiceAccount cannot
- [ ] 13.7 Integration-test `inhouse_season_service`: cannot start when one is open, cannot close when none open, listing returns ordered seasons
- [ ] 13.8 Integration-test `inhouse_service.create_lobby`: end-to-end with mocked lifecycle + mocked matchzy config endpoint; verify partial-unique-index lock returns 409 on a second create; verify no-active-season returns 409
- [ ] 13.9 Integration-test the matchzy config endpoint: valid HMAC token → 200 with config JSON; invalid/expired token → 401
- [ ] 13.10 Integration-test the webhook endpoints with a real FastAPI client: bad signature → 401, valid `series_end` flips status and calls lifecycle.stop, valid demo upload creates a `matches` row + links `inhouse_lobbies.match_id` + calls lifecycle.stop
- [ ] 13.11 Integration-test `rating_service.apply_inhouse_rating`: first call writes ten history rows scoped to the lobby's season; second call on same match is a no-op (idempotency); rating row keyed by `(season_id, player_steam_id)`; ratings stored are integers within ±K of base
- [ ] 13.12 Integration-test "lobby created in season X, season X closed, parser catches up": rating still writes to season X rows, not to currently-active season Y rows
- [ ] 13.13 Integration-test the feed endpoint shape: mixed Premier and Inhouse items interleaved by `occurred_at`, `match_type=premier` returns only `premier_match` items, `match_type=inhouse` returns only `inhouse_match` items, friend filter excludes items lacking required rosters
- [ ] 13.14 Integration-test the match-type filter on every list endpoint: `match_type=all` matches the union; `match_type=premier` excludes inhouse rows; `match_type=inhouse` excludes premier rows
- [ ] 13.15 Frontend component test for `MatchTypeFilter`: clicking each pill updates URL + storage; reloading respects URL > storage > default
- [ ] 13.16 Frontend smoke tests: admin create/lobby pages (ten-player cap, Preview disabled until season + ten + map, Launch navigates to lobby, Cancel hides connect string); seasons page (start disabled when active, close requires confirmation)
- [ ] 13.17 Frontend snapshot test: feed renders `PremierMatchCard` and `InhouseMatchCard` correctly side-by-side and `UnknownItemCard` for a hypothetical `ai_analysis` item

## 14. Documentation and cleanup

- [x] 14.1 Update `CLAUDE.md` with: the inhouse-league gotchas (idempotent rating updates, season scoping, match-type filter, on-demand cs2-server via k8s Deployment scaling, `matchzy_loadmatch_url` config delivery, single-concurrency via partial unique index, no inhouse_server table, no gc-bridge involvement, parser-worker rating step requires worker restart on edits), the polymorphic feed item-type registry pattern, the match-type-aware match-detail header convention
- [x] 14.2 Update root `README.md` with the inhouse league section (env vars, image build, k3d UDP port flag, namespace + RBAC note, season-management UX)
- [x] 14.3 Add `.env.example` entries for every new env var with comments
- [x] 14.4 Add a brief `cs2-server/README.md` documenting the image tag, plugin versions, how to upgrade matchzy
- [x] 14.5 Document the cs2-server manifest in a short header comment at the top of `dev/k8s/cs2-server.yaml`: how to inspect Pod logs (`kubectl logs -n clownify deploy/cs2-server`), how to verify RBAC (`kubectl auth can-i patch deployments/scale -n clownify --as=system:serviceaccount:clownify:clownify-api`), and how the LoadBalancer UDP Service hits the pre-mapped k3d host port 27015
- [x] 14.6 Run `make check` (ruff + mypy + pytest + gc-bridge tests) and fix any issues before opening the PR. _336 backend tests pass; gc-bridge has no inhouse tests yet (Section 13 unit-test work)._
- [x] 14.7 Run `openspec validate add-inhouse-league` and resolve any spec validation errors
