## ADDED Requirements

### Requirement: Inhouse seasons govern rating scope

The system SHALL maintain an `inhouse_seasons` table holding one row per season (id, name, started_at, ended_at nullable, created_by_steam_id). At most one row SHALL have `ended_at IS NULL` at any moment — that row is the **active** season. All inhouse rating tables (`player_inhouse_rating`, `inhouse_rating_history`) and every `inhouse_lobbies` row SHALL be scoped to a season via a `season_id` FK. There SHALL be no implicit "default" season; ratings only exist within a season.

#### Scenario: At most one active season
- **WHEN** an admin attempts to start a new season while another season has `ended_at IS NULL`
- **THEN** the backend returns HTTP 409 identifying the still-active season; no new season row is inserted

#### Scenario: Closing the active season
- **WHEN** an admin closes the active season
- **THEN** the row's `ended_at` is set to `now()`; future inhouse lobby creation is blocked until a new season is started

#### Scenario: Past seasons remain queryable
- **WHEN** the user requests rating data for a closed season
- **THEN** the backend returns the `player_inhouse_rating` rows and `inhouse_rating_history` rows that carry that `season_id`, unchanged after season close

### Requirement: Admin manages seasons

An admin SHALL be able to: (a) list all seasons (active + closed) ordered by `started_at` descending; (b) start a new season by name (rejected if one is already active); (c) close the active season (rejected with HTTP 409 if no season is active). Closing a season SHALL NOT mutate any existing rating row; it only marks the season terminated.

#### Scenario: Start a new season after closing the previous
- **WHEN** the active season is closed and the admin posts a new-season request with name "Spring 2026"
- **THEN** a new `inhouse_seasons` row exists with `ended_at IS NULL` and the requested name; this is the new active season

#### Scenario: Close with no active season
- **WHEN** the admin posts a close-season request and no `inhouse_seasons` row has `ended_at IS NULL`
- **THEN** the backend returns HTTP 409 explaining there is no active season to close

### Requirement: Admin creates an inhouse lobby by selecting players and a map

An admin SHALL be able to create an inhouse lobby by selecting exactly ten registered friends and exactly one map from the active competitive pool. The backend SHALL require an active season; if none exists the request SHALL be rejected. The backend SHALL reject creation if fewer or more than ten players are selected, if any selected player is not a registered friend, or if the same player is selected twice. The new `inhouse_lobbies` row SHALL carry the active season's id and status `pending`.

#### Scenario: Valid creation under an active season
- **WHEN** an authenticated admin POSTs ten distinct `is_friend = true` SteamIDs plus one supported map and an active season exists
- **THEN** the backend computes balanced teams (using ratings from that season), inserts an `inhouse_lobbies` row with `status = "pending"` and `season_id = <active>`, scales the cs2-server Deployment to 1 replica, waits for it to become Ready and matchzy to report healthy, RCONs `matchzy_loadmatch_url`, and returns the lobby id plus connect string

#### Scenario: No active season
- **WHEN** the admin POSTs a valid ten-player roster but every `inhouse_seasons` row has `ended_at` set
- **THEN** the backend returns HTTP 409 explaining a season must be started before lobbies can be created; no row is inserted and the cs2-server is not scaled up

#### Scenario: Wrong player count
- **WHEN** the admin POSTs nine or eleven SteamIDs
- **THEN** the backend returns HTTP 400 with an error explaining inhouse lobbies require exactly ten players

#### Scenario: Non-friend player selected
- **WHEN** the admin POSTs ten SteamIDs of which one has `is_friend = false`
- **THEN** the backend returns HTTP 400 identifying the disallowed SteamID; no `inhouse_lobbies` row is created and the server is not scaled up

#### Scenario: Duplicate SteamID in selection
- **WHEN** the admin POSTs a list where the same SteamID appears twice
- **THEN** the backend returns HTTP 400 and no lobby is created

### Requirement: Auto-balanced team assignment by season ELO

For every inhouse lobby, the backend SHALL partition the ten selected players into two five-player teams (team A and team B) to minimize the absolute difference between the two teams' rating sums **within the active season**. Each player's rating SHALL come from `player_inhouse_rating.rating` filtered by the active `season_id` (default 1000 if no row exists for the player in this season). The partition SHALL be deterministic for a given input — equal-rating ties SHALL resolve by ascending SteamID — so the same player set produces the same teams. Admins SHALL NOT be able to override the assignment in this change.

#### Scenario: Balanced split using season ratings
- **WHEN** ten friends are selected and the active season has ratings [1200, 1180, 1100, 1100, 1050, 1000, 980, 950, 900, 850] for them
- **THEN** the partition the backend chooses has the minimum possible |sum(A) - sum(B)| across all 5-vs-5 splits of the ten

#### Scenario: Player without a season-scoped rating row
- **WHEN** one of the selected friends has no row in `player_inhouse_rating` for the active season
- **THEN** the balancer treats their rating as 1000 (the season's base rating) for the purposes of the split, even if the same friend has a rating row in a closed prior season

#### Scenario: Deterministic tie-break
- **WHEN** two or more distinct partitions yield identical |sum(A) - sum(B)| values
- **THEN** the backend totally orders candidate partitions by the lexicographically smaller ascending-SteamID list of team A, then ascending-SteamID list of team B, and selects the first; this produces the same teams on repeated requests for the same input

#### Scenario: Preview endpoint does not scale up the server
- **WHEN** the admin posts a preview request with ten player ids and a map under an active season
- **THEN** the backend returns the proposed team split and the per-player rating without writing an `inhouse_lobbies` row and without touching the cs2-server Deployment

### Requirement: Single concurrent inhouse lobby enforced by partial unique index

The database SHALL enforce that at most one `inhouse_lobbies` row has `status IN ('pending', 'live')` at any time, via a partial unique index. The application SHALL also check this invariant before insert to return a friendly HTTP 409 rather than a constraint violation, but the index SHALL be the authoritative backstop.

#### Scenario: Second lobby while one is live
- **WHEN** an admin attempts to create an inhouse lobby while `inhouse_lobbies.status` is `pending` or `live` for any existing row
- **THEN** the backend returns HTTP 409 identifying the in-flight lobby id; no new row is created and the cs2-server is not scaled up a second time

#### Scenario: Constraint catches racing concurrent inserts
- **WHEN** two concurrent admin requests both pass the application pre-check and attempt to INSERT
- **THEN** the second INSERT fails with a unique-violation; the backend converts that error into HTTP 409 and returns it to the losing request

#### Scenario: New lobby after the previous one terminates
- **WHEN** the previous inhouse lobby has reached `complete` or `cancelled`
- **THEN** a new creation request proceeds normally (subject to active-season and other guards)

### Requirement: Lobby status transitions from pending to live on matchzy series_start

When matchzy posts a `series_start` (or first per-round event indicating the match has begun) to the match-event webhook endpoint, the backend SHALL transition the matching `inhouse_lobbies.status` from `pending` to `live` and set `started_at = now()`. If the lobby is already `live`, `complete`, or `cancelled`, the event SHALL be acknowledged with HTTP 200 and no row mutation.

#### Scenario: Series-start flips pending to live
- **WHEN** matchzy posts a `series_start` event referencing a lobby currently in `pending` status
- **THEN** the row's `status` becomes `live`, `started_at` is set to `now()`, and the response is HTTP 200

#### Scenario: Series-start on a non-pending lobby is a no-op
- **WHEN** matchzy posts a `series_start` event referencing a lobby in `live`, `complete`, or `cancelled` status
- **THEN** the response is HTTP 200 and no row is altered

### Requirement: On-demand cs2-server lifecycle via Kubernetes

The CS2 dedicated server SHALL be deployed as a Kubernetes Deployment with `replicas: 0` as the resting state. The backend SHALL scale the Deployment to 1 at lobby-creation time and back to 0 after the lobby terminates (`series_end` webhook received OR admin cancellation). The Deployment's Pod SHALL mount a PersistentVolumeClaim for the CS2 install so the ~30 GB install persists across scale cycles.

#### Scenario: Server scales up on lobby creation
- **WHEN** an admin successfully creates an inhouse lobby
- **THEN** the backend patches the cs2-server Deployment's `/scale` subresource to `replicas = 1`, polls until `readyReplicas >= 1` AND the matchzy `status` RCON command returns ready (with a configurable timeout), then RCONs `matchzy_loadmatch_url`

#### Scenario: Server scales down on lobby completion
- **WHEN** matchzy posts a terminal `series_end` event AND the demo upload completes successfully
- **THEN** the backend patches the cs2-server Deployment's `/scale` subresource to `replicas = 0`; `inhouse_lobbies.status` reflects `complete`

#### Scenario: Server scales down on cancellation
- **WHEN** an admin cancels a lobby that is in `pending` or `live` status
- **THEN** the backend issues a best-effort RCON abandon, then scales the Deployment to 0 regardless of RCON outcome

#### Scenario: Idle cluster consumes no CS2 Pod
- **WHEN** the cluster is up and no inhouse lobby is `pending` or `live`
- **THEN** the cs2-server Deployment shows `replicas: 0`; `kubectl get pods -l app=cs2-server` returns no rows; only the PVC remains bound

#### Scenario: Scale-up failure
- **WHEN** the backend's patch-scale request to the k8s API fails (RBAC missing, Deployment not found, image pull error stuck)
- **THEN** the `inhouse_lobbies` row is marked `cancelled`, the backend attempts to scale back to 0 (best-effort), and the admin endpoint returns HTTP 502 with the underlying error

#### Scenario: Readiness timeout
- **WHEN** the Deployment scales but `readyReplicas` does not reach 1 within the configured timeout (default 90 seconds)
- **THEN** the backend scales the Deployment back to 0, marks the lobby `cancelled`, and returns HTTP 504 identifying the timeout

### Requirement: Kubernetes API access scoped to the clownify namespace

The api Pod's ServiceAccount (`clownify-api`, created by the prereq change in the `clownify` namespace) SHALL be granted a Role in the `clownify` namespace permitting `patch` on `deployments/scale` and `get`/`list`/`watch` on `deployments` and `pods`. The cs2-server Deployment SHALL live in the same `clownify` namespace, so no cross-namespace RoleBinding is needed. The Role SHALL NOT grant cluster-wide privileges, write access to other resources, or node-level access. parser-worker, ingest-worker, gc-bridge, and frontend Pods SHALL run under different ServiceAccounts that do NOT have this Role bound.

#### Scenario: RBAC permits scaling only
- **WHEN** the api Pod's lifecycle module patches `deployments/scale` for `cs2-server` in the `clownify` namespace
- **THEN** the operation succeeds; an analogous attempt to delete the Deployment or modify its spec (beyond `/scale`) fails with HTTP 403 from the k8s API

#### Scenario: Other workloads cannot scale
- **WHEN** the parser-worker Pod attempts (in a test or via misuse) to patch `deployments/scale`
- **THEN** the k8s API rejects the request with HTTP 403 because the parser-worker ServiceAccount does not have the Role bound

### Requirement: matchzy config delivery via URL fetch

Instead of a shared filesystem, the backend SHALL serve the matchzy match configuration over HTTP and direct matchzy to fetch it via the `matchzy_loadmatch_url` RCON command. The api SHALL expose `GET /api/inhouse/lobbies/{id}/matchzy-config` returning the JSON config (matchid, both teams' SteamID-to-name maps, single-entry maplist, webhook URLs for events and demo upload). The endpoint SHALL be authenticated by a per-lobby HMAC token included in the URL path or query parameter, signed with `MATCHZY_CONFIG_AUTH_SECRET`; unauthenticated requests SHALL receive HTTP 401.

#### Scenario: Config fetched by matchzy
- **WHEN** the backend RCONs `matchzy_loadmatch_url <signed-url>` and matchzy GETs the URL
- **THEN** the api validates the HMAC, returns 200 with the JSON config, and matchzy loads it

#### Scenario: Unsigned config request rejected
- **WHEN** any client (including a misconfigured matchzy) GETs the config endpoint without a valid HMAC token
- **THEN** the api returns HTTP 401 and the lobby state is not exposed

#### Scenario: Config endpoint matches the lobby's current state
- **WHEN** matchzy fetches the config
- **THEN** the response reflects the team rosters and map recorded on the `inhouse_lobbies` row at fetch time

### Requirement: Lobby connect information

While an inhouse lobby is in `pending` or `live` status, the backend SHALL return connect info for any signed-in user who is one of the ten selected players or an admin: a console connect string (`connect <public-host>:<game-port>`) and a `steam://connect/<public-host>:<game-port>` deep link for one-click join. There SHALL be no join password: access to the server is gated by SteamID, not by a shared secret. matchzy kicks any connecting player whose SteamID is not in the loaded match roster, and `matchzy_kick_when_no_match_loaded` blocks all joins while no match is loaded (the engine's `sv_password` is never set). Anonymous users and signed-in users who are not selected SHALL NOT see the connect info.

#### Scenario: Selected player sees connect info
- **WHEN** a signed-in friend who is one of the ten selected players requests the lobby detail
- **THEN** the response includes the console connect string and the `steam://connect` deep link (host and port, no password)

#### Scenario: Outsider hidden from connect info
- **WHEN** a signed-in friend who is NOT one of the ten selected players requests the lobby detail
- **THEN** the response omits the connect string

#### Scenario: Anonymous user hidden from everything
- **WHEN** an anonymous client requests the lobby detail of a lobby still in pending/live
- **THEN** the response includes only public lobby metadata (status, map, teams) and no server endpoint or password

### Requirement: matchzy webhook authentication

The backend SHALL expose two endpoints — match-event and demo-upload — for matchzy callbacks. Both SHALL be authenticated by an HMAC-SHA256 signature over the request body using a shared secret (`MATCHZY_WEBHOOK_SECRET`). Requests with a missing, malformed, or stale (more than 5 minutes old by timestamp header) signature SHALL be rejected with HTTP 401 and SHALL NOT alter any state.

#### Scenario: Valid signature accepted
- **WHEN** matchzy POSTs an event with a header `X-Matchzy-Signature: sha256=<hex>` whose value matches HMAC-SHA256(body, MATCHZY_WEBHOOK_SECRET)
- **THEN** the backend processes the event and returns HTTP 200

#### Scenario: Missing signature rejected
- **WHEN** a request arrives with no signature header
- **THEN** the backend returns HTTP 401 and writes no rows

#### Scenario: Stale signature rejected
- **WHEN** the signature header's timestamp is older than 5 minutes
- **THEN** the backend returns HTTP 401 even if the HMAC matches

### Requirement: Match-end event handling

When matchzy POSTs a `series_end` (or equivalent terminal) event to the match-event endpoint, the backend SHALL flip the corresponding `inhouse_lobbies.status` to `complete` and set `ended_at = now()`. The cs2-server Deployment SHALL NOT be scaled down on `series_end` alone — the server must remain running so matchzy can upload the demo. Scale-down happens once **both** the `series_end` event and the demo upload have been processed (see the demo-upload requirement). Per-round events MAY be ignored in this change.

#### Scenario: Series-end flips status without scaling down
- **WHEN** matchzy posts a `series_end` event referencing the active lobby's matchid
- **THEN** `inhouse_lobbies.status` becomes `complete`, `ended_at` is set, and the cs2-server Deployment remains at `replicas: 1` so matchzy can upload the demo

#### Scenario: Series-end for unknown matchid
- **WHEN** matchzy posts an event whose matchid does not match any `inhouse_lobbies` row
- **THEN** the backend logs a warning and returns HTTP 200; no rows are altered and no scale operation is performed

### Requirement: Demo upload handoff to the parse pipeline

When matchzy POSTs a demo to the demo-upload endpoint (authenticated by HMAC), the backend SHALL store the demo in S3 under the same bucket, auth, and retention as Premier demos using a source-prefixed object key (`demos/inhouse-<matchzy-matchid>.dem.bz2`), insert a `matches` row with `match_type = "inhouse"`, `download_status = "complete"`, `analysis_status = "pending"`, and link the `inhouse_lobbies.match_id` to the new row. The `matches.share_code` SHALL be NULL for inhouse rows. The existing parser-worker `parse` job SHALL then claim and parse the demo identically to Premier demos. Once both the `series_end` event and the demo upload have been processed for a given lobby, the backend SHALL scale the cs2-server Deployment back to 0. The scale-down SHALL be idempotent — duplicate completion events SHALL NOT trigger redundant scale operations.

#### Scenario: Demo received and queued, server scales down
- **WHEN** matchzy uploads a demo for an inhouse lobby that has already received its `series_end` event
- **THEN** the demo is written to S3 at `demos/inhouse-<matchzy-matchid>.dem.bz2`, a new `matches` row exists with `match_type = "inhouse"` and `analysis_status = "pending"`, `inhouse_lobbies.match_id` references it, and the cs2-server Deployment is scaled to 0

#### Scenario: Demo arrives before series_end (out-of-order)
- **WHEN** matchzy uploads the demo before posting `series_end`
- **THEN** the demo is stored and the `matches` row is created, but the cs2-server is NOT scaled down until `series_end` also arrives

#### Scenario: Demo received for unknown matchid
- **WHEN** matchzy uploads a demo whose matchid does not match any `inhouse_lobbies` row
- **THEN** the demo is discarded, the backend returns HTTP 404, and no `matches` row is created

#### Scenario: Duplicate demo upload
- **WHEN** matchzy uploads the same demo twice (retry after a network blip)
- **THEN** the second upload is detected as a duplicate (same matchzy matchid → `inhouse_lobbies.match_id` already set) and the backend returns HTTP 200 without inserting a second `matches` row or overwriting the existing demo; the scale-down does not run a second time

### Requirement: Per-player season-scoped inhouse ELO rating

The system SHALL maintain `player_inhouse_rating` rows keyed by `(season_id, player_steam_id)` tracking each registered friend's current ELO rating within that season, games-played count, and last-updated timestamp. A new season SHALL start every player at the base rating with `games_played = 0` — rating values from prior seasons SHALL NOT carry forward. The base rating for any friend without a row in the active season SHALL be 1000. The K-factor SHALL be configurable via `INHOUSE_ELO_K_FACTOR` (default 32). The expected score between two teams SHALL be the standard ELO logistic over the mean of each team's per-player ratings.

#### Scenario: First inhouse match of a new season
- **WHEN** a friend's first match of a freshly started season is rated
- **THEN** a row is inserted into `player_inhouse_rating` for `(season_id, player_steam_id)` with `rating = 1000` before applying the delta, regardless of their rating in any prior closed season

#### Scenario: Rating reset between seasons
- **WHEN** a friend ended the previous season with `rating = 1240` and the admin starts a new season
- **THEN** queries against the new season's ratings show that friend at 1000 (no row exists for them in the new season until their first match); queries against the closed season still return 1240

#### Scenario: Rating delta scales by score margin
- **WHEN** team A wins 13–11 (margin 2) and team B has the same pre-match average rating as team A
- **THEN** the delta applied to a team-A player is smaller than the delta that would apply to the same player in a 13–0 (margin 13) result with identical pre-match ratings

### Requirement: Post-parse rating update for inhouse matches

After the parser-worker successfully writes per-round outcomes and per-player stats for a match where `matches.match_type = "inhouse"`, the backend SHALL compute and apply ELO deltas for the ten players in that match exactly once, within the season the lobby was created under. The update SHALL write one `inhouse_rating_history` row per player containing `season_id`, `rating_before`, `rating_after`, and `delta`, and SHALL update `player_inhouse_rating.(rating, games_played)` atomically.

#### Scenario: Rating update runs once on first parse
- **WHEN** an inhouse match completes its first successful parse
- **THEN** ten `inhouse_rating_history` rows are written (one per player, all carrying the lobby's `season_id`); each player's `player_inhouse_rating` row for that season reflects the new value; `games_played` increments by one

#### Scenario: Lobby created in a now-closed season still rates against that season
- **WHEN** a lobby was created in season X, season X was closed before the parser caught up, and parsing now completes
- **THEN** the rating update writes history rows with `season_id = X` and updates `player_inhouse_rating` rows scoped to season X (not the currently-active season)

#### Scenario: No rating update for Premier matches
- **WHEN** a `matches` row with `match_type = "premier"` is parsed
- **THEN** no `inhouse_rating_history` rows are written and no `player_inhouse_rating` row is altered

### Requirement: Idempotent rating updates on re-parse

The combination of (`match_id`, `player_steam_id`) in `inhouse_rating_history` SHALL be UNIQUE. Re-parsing an already-rated inhouse match SHALL NOT apply a second delta to `player_inhouse_rating`. If the re-parse would produce a different result (e.g., score corrected by a fresh parse), the system SHALL leave the prior rating history in place and log a warning rather than retroactively rewrite it.

#### Scenario: Re-parse preserves prior rating
- **WHEN** an admin triggers re-parse of an already-rated inhouse match
- **THEN** no new `inhouse_rating_history` rows are inserted, `player_inhouse_rating` rows are unchanged, and the existing per-player history rows remain pinned to their original deltas

#### Scenario: Reverse-delta on retroactive cancel is out of scope
- **WHEN** an admin marks an already-rated match as cancelled after the fact
- **THEN** no automatic ELO reversal is applied (retroactive correction is out of scope for this change); the admin is shown a warning explaining this

### Requirement: Lobby cancellation before completion

While an inhouse lobby is in `pending` or `live` status, an admin SHALL be able to cancel it. Cancellation SHALL flip the row to `status = "cancelled"`, issue a best-effort RCON abandon to the cs2-server, scale the Deployment to 0, and detach the singleton lock (since the partial unique index no longer matches a cancelled row). Cancellation SHALL NOT trigger rating updates and SHALL NOT create a `matches` row even if a partial demo exists on the server.

#### Scenario: Admin cancels a live lobby
- **WHEN** an admin POSTs the cancel endpoint while the lobby is `pending` or `live`
- **THEN** the row's status becomes `cancelled`, the cs2-server is sent a best-effort `matchzy_endmatch` over RCON and then scaled to 0, and no `matches` row is created

#### Scenario: Cancel of a completed lobby rejected
- **WHEN** an admin POSTs the cancel endpoint for a lobby already in `complete` status
- **THEN** the backend returns HTTP 409 explaining that completed lobbies cannot be cancelled (rating reversal is out of scope)

### Requirement: Inhouse rating history available for charting

The backend SHALL expose a per-player rating-history endpoint returning the ordered list of `(season_id, match_id, played_at, rating_before, rating_after, delta)` rows for a registered friend. The endpoint SHALL accept a `season_id` filter (default: active season) and an open-ended `since`/`until` date-range filter. The response SHALL be ordered ascending by `played_at` within the requested season.

#### Scenario: Default to active season
- **WHEN** the player profile requests rating history without a `season_id` parameter
- **THEN** the response contains only rows belonging to the active season ordered by ascending `played_at`

#### Scenario: Explicit season selection
- **WHEN** the request includes `season_id=<closed-season-id>`
- **THEN** the response contains the rating history for that closed season; the active-season rows are excluded

#### Scenario: History for player with no inhouse matches in the season
- **WHEN** the endpoint is called for a friend who has not played in the requested season
- **THEN** the response is an empty list and HTTP 200 (not 404)
