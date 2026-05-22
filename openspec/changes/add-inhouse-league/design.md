## Context

Clownify today is a Premier-only pipeline: `ingest-worker` walks each friend's Steam share-code chain via the `gc-bridge` sidecar, the `parser-worker` parses every demo with awpy, and the React SPA presents feed / match detail / leaderboard / player profile views. There is no way to organize a 5v5 between a specific set of friends, no server hosting, no demo-receipt path that isn't initiated by the backend pulling from Valve's CDN, no per-friend competitive rating distinct from raw HLTV stats, no season concept, and the feed assumes every item is a Premier match shown from a friend's perspective.

This change adds (1) an on-demand self-hosted CS2 dedicated server running as a Kubernetes Deployment that scales 0↔1 on demand, (2) an admin lobby-creation flow gated by a season, (3) a matchzy-driven runtime, (4) an HMAC-authenticated demo intake path, (5) a season-scoped ELO rating system layered on top of the existing parse pipeline, (6) a polymorphic feed that interleaves Premier and Inhouse items and is forward-compatible with future item types, (7) a match-type-aware match-detail header that uses a team-vs-team layout for inhouse matches instead of the friend-perspective layout, and (8) a global "match type" filter so users can scope every list view to Premier, Inhouse, or both.

The change **depends on a separate prerequisite change `migrate-dev-to-k8s`** that moves the existing six services from docker-compose to Kubernetes manifests with k3d + Tilt for the dev loop. With that prereq in place, `add-inhouse-league` is k8s-native end-to-end: no compose code path, no Docker SDK, no docker socket, no dev/prod drift.

## Goals / Non-Goals

**Goals**

- Admin creates an inhouse lobby by picking ten friends and a map; teams are auto-balanced by ELO scoped to the active season.
- A self-hosted CS2 server (Kubernetes Deployment with matchzy installed) is scaled to 1 replica on demand at lobby-creation time and scaled back to 0 after the match terminates. Idle clusters consume no CS2 Pod.
- The inhouse demo flows through the existing `parser-worker` parse path with **no special-casing** in the parse code itself — the only branch is a post-parse rating-update step gated on `matches.match_type = "inhouse"`.
- Per-friend ELO rating is persisted per season with per-match history; updates are idempotent on re-parse.
- Admin can start and close seasons; closing a season ends rating updates for it; starting a new season resets ratings to base (1000) without disturbing past-season history.
- The feed endpoint returns a heterogeneous list of typed items (`premier_match`, `inhouse_match`, …) ordered by event time, with a frontend card registry keyed by `type` so future item types land without touching the existing renderers.
- The match-detail page branches on `matches.match_type`: Premier keeps friend-perspective layout, Inhouse renders team-vs-team in the order recorded on `inhouse_lobbies`.
- Every list view (feed, leaderboard, profile, matches list, highlights) responds to a global `source = all | premier | inhouse` filter, with `all` as the default.
- Same code paths in dev and prod. The api Pod's lifecycle module talks to the k8s API identically against k3d (dev) and the prod cluster.

**Non-Goals**

- Migrating the rest of the stack to k8s — that's the prerequisite change.
- Server pool / multiple concurrent inhouse lobbies. One Deployment, one match.
- Manual team assignment or captains-pick draft.
- Map veto, BO3, side selection, knife-round customization.
- Glicko-2 or stat-weighted MMR.
- Scheduling, RSVPs, Discord/email notifications.
- Spectator slots, coach slots, ringers, substitutions.
- Open-lobby / matchmaking-queue UX.
- Retroactive rating reversal when a match is cancelled or re-parsed with a different outcome.
- Implementing the `ai_analysis` feed item type. The polymorphic envelope is built to accept it later, but no implementation lands in this change.
- Horizontal pod autoscaling, multi-replica cs2-server, or any auto-scaling beyond 0↔1 manual scale.

## Decisions

### D1. CS2 hosting: Kubernetes Deployment, on-demand 0↔1 scaling

The cs2-server is a `Deployment` (single replica when active) with a `PersistentVolumeClaim` for the ~30 GB CS2 install. Default `replicas: 0` so the cluster sits idle when no match is in flight. The backend scales the Deployment to 1 at lobby creation and back to 0 at termination. The CS2 install + matchzy plugin persist on the PVC across scale cycles so cold-start times are bounded by Pod scheduling + game-server boot (~30–60s), not by a 30 GB image pull.

Rationale:

- Stateless scaling fits the lifecycle: only one server runs at a time, no peer coordination needed, no stable identity required → Deployment is sufficient (no StatefulSet).
- 0 replicas means zero CS2 resource usage when idle, satisfying the user's "don't occupy resources when no active match" requirement.
- Single replica means no concurrent-game-server problems, no shared-state concerns, no leader election. The "future server pool" framing is explicitly rejected (see D11).

The Pod template:

- Container: `joedwards32/cs2:<pinned-tag>` + matchzy (MetaMod + CounterStrikeSharp) installed via an init container or baked image extension.
- Volumes: a single PVC `cs2-install-pvc` mounted at `/home/steam/cs2`.
- Resources: request 2 CPU / 4Gi memory; limit 4 CPU / 8Gi. Tunable per cluster.
- Ports: TCP RCON (ClusterIP Service only); UDP 27015 (NodePort or LoadBalancer Service, env-specific).

### D2. Backend ↔ k8s: official `kubernetes` Python client, in-cluster auth, scoped RBAC

`app/inhouse/server_lifecycle.py` is the **only** module that talks to the k8s API. It uses the official `kubernetes` Python client with in-cluster config (mounted ServiceAccount token at `/var/run/secrets/kubernetes.io/serviceaccount`).

The api Pod runs under the `clownify-api` ServiceAccount (created in the `clownify` namespace by the prereq change). The cs2-server Deployment lives in the same `clownify` namespace. This change adds a `Role` (in `clownify`) bound to `clownify-api` granting:

- `apps/v1`: `get`, `list`, `watch`, `patch` on `deployments` (specifically the `/scale` subresource for `patch`)
- `core/v1`: `get`, `list`, `watch` on `pods`

No cross-namespace RoleBinding is needed. No cluster-wide permissions. parser-worker, ingest-worker, gc-bridge, and frontend Pods use different ServiceAccounts in the same namespace without this Role bound.

Lifecycle module API:

```python
class ServerLifecycle:
    def start_and_wait_healthy(self, timeout: int = 90) -> None:
        # patch_namespaced_deployment_scale(replicas=1)
        # poll deployment.status.ready_replicas until >= 1 (or timeout)
        # poll RCON port until accepts (or timeout)
        # send 'status' RCON; verify matchzy ready output (or timeout)

    def stop(self) -> None:
        # patch_namespaced_deployment_scale(replicas=0); idempotent

    def status(self) -> Literal["absent", "scaling", "pending", "running", "terminating"]:
        # read deployment.status.replicas + pod phase
```

Both `start_and_wait_healthy` and `stop` are idempotent — a duplicate call against an already-running Pod is a no-op; same for stop against a 0-replica Deployment.

**Why over alternatives:**

- Docker SDK + `docker.sock` was the previous design. Rejected in favor of k8s-everywhere to eliminate dev/prod drift.
- A separate `cs2-orchestrator` sidecar exposing `POST /start` over the cluster network would let the api Pod be even more privilege-restricted. Considered worthwhile but deferred — the dedicated ServiceAccount + namespace-scoped Role is already tight, and a sidecar adds a service to wire up + test.

### D3. Match plugin: matchzy

matchzy is the modern CS2 successor to get5 (CSGO-only, abandoned). It's a CounterStrikeSharp plugin that:

- Reads match configuration from a JSON document delivered via the `matchzy_loadmatch_url <url>` console command.
- Auto-assigns connecting SteamIDs to the team configured in that JSON.
- Runs knife round, halftime side swap, optional OT.
- Posts events (`series_start`, `round_end`, `series_end`, …) to a configurable HTTP webhook URL.
- Uploads the finished demo to another configurable HTTP URL.

No competitive alternative exists for CS2 inhouse leagues.

### D4. matchzy config delivery: HTTP URL fetch (not shared volume)

Instead of writing matchzy JSON files to a shared filesystem (which would require a ReadWriteMany PVC in k8s and a docker volume mount in compose), the api **serves the matchzy config over HTTP** from a per-lobby endpoint and tells matchzy to fetch it via `matchzy_loadmatch_url`.

Lifecycle:

1. Backend scales the cs2-server Deployment to 1; waits for Ready.
2. Backend opens an RCON connection to the cs2-server ClusterIP Service.
3. Backend issues `matchzy_loadmatch_url http://api.clownify.svc.cluster.local:8000/api/inhouse/lobbies/{id}/matchzy-config?token=<hmac>` (plain HTTP — traffic stays inside the cluster network; no TLS plumbing in scope).
4. matchzy (running in the cs2-server Pod) GETs that URL from inside the cluster.
5. api validates the HMAC, renders the JSON config from the live `inhouse_lobbies` row, returns 200.
6. matchzy loads the match.

Benefits:

- Identical pattern in dev (k3d) and prod (any k8s).
- No ReadWriteMany PVC requirement (dev k3d's default PVC class is ReadWriteOnce).
- The config is computed from the DB row at fetch time → always reflects current state; no risk of stale files.

The per-lobby HMAC token is signed over `(lobby_id, expiry)` with `MATCHZY_CONFIG_AUTH_SECRET`. Tokens expire 15 minutes after issuance; matchzy fetches the config shortly after `matchzy_loadmatch_url` is issued so the window is small.

### D5. Webhook authentication: HMAC-SHA256 + timestamp window

Both webhook endpoints (`POST /api/inhouse/webhooks/match-event` and `POST /api/inhouse/webhooks/demo`) authenticate via HMAC-SHA256 over the canonical string `"<timestamp>.<raw-request-body>"`, signed with `MATCHZY_WEBHOOK_SECRET`. The signature arrives in header `X-Matchzy-Signature: sha256=<hex>`; the timestamp arrives in header `X-Matchzy-Timestamp: <unix-seconds>`. Reject (HTTP 401, no state change) when any of the following are true: signature header missing or malformed; timestamp header missing or older than 5 minutes; computed HMAC does not match.

Note: matchzy upstream may not natively emit these exact header names or this canonical string. If the upstream signing format differs, the cs2-server image ships a small adapter (or matchzy is configured per its docs) to produce this contract. Document the exact mapping in `cs2-server/README.md` so matchzy upgrades preserve the signing format.

Note: `MATCHZY_WEBHOOK_SECRET` (events + demo) and `MATCHZY_CONFIG_AUTH_SECRET` (config fetch) are deliberately separate keys so a compromise of one doesn't escalate.

### D6. Seasons as the rating scope, not an attribute on rating rows

`player_inhouse_rating` is keyed `(season_id, player_steam_id)` rather than keyed by `player_steam_id` with a `season_id` attribute. Rationale:

- Querying "active-season ratings" is a simple `WHERE season_id = :active`.
- Past-season rating data is preserved by the simple presence of historical rows; no archive table or "snapshot at season close" step is needed.
- Cross-season aggregations are explicit.
- New seasons "reset" by virtue of no rows existing yet; the first match in a new season inserts fresh `rating = 1000` rows. There is no destructive operation at season close.

Closing a season is a single UPDATE setting `ended_at = now()` on the active row. Starting a new season is a single INSERT guarded by a partial unique index that aborts if any row has `ended_at IS NULL`. The `inhouse_lobbies.season_id` is stamped at creation time, so a lobby that started in season X is rated against season X even if the parser catches up after X has closed.

### D7. Auto-balance algorithm: brute-force exhaustive partition

For ten players there are `C(10,5) / 2 = 126` distinct A-vs-B partitions. Enumerating all 126, computing |sum(A) - sum(B)|, and picking the minimum is trivial. Tie-break: total-order candidate partitions by the lexicographically smaller ascending-SteamID list of team A, then ascending-SteamID list of team B — this makes the algorithm fully deterministic (a "lowest SteamID in team A" rule alone could leave two valid partitions).

### D8. Rating: ELO with score-margin scaling

Base 1000, K=32 (env-configurable), premier matches do **not** affect this rating. Standard ELO with a small margin term:

```
team_rating(T) = mean(player_rating[i] for i in T)
expected_A = 1 / (1 + 10 ** ((team_rating(B) - team_rating(A)) / 400))
actual_A = win_indicator + bounded_margin_bonus
delta_A = K * (actual_A - expected_A)
```

`win_indicator` is `1.0` if A won, `0.0` if A lost, `0.5` if tied. `bounded_margin_bonus` is `clamp(0, (score_A - score_B) / 13, 0.25)` for wins (negative of that for losses), capped at ±0.25. This means `actual_A` can exceed the conventional `[0, 1]` ELO range (up to `1.25` on a 13-0 win, down to `-0.25` on a 0-13 loss). This is intentional — the score margin rewards/punishes blowouts beyond what vanilla ELO would allow. The sum `actual_A + actual_B` always equals 1.0 so team deltas remain zero-sum. Each player gets the team delta. Per-player carry of personal performance is out of scope.

### D9. Idempotent rating updates

`inhouse_rating_history` has `UNIQUE (match_id, player_steam_id)`. The rating-update step uses `INSERT ... ON CONFLICT DO NOTHING` inside a transaction that also updates `player_inhouse_rating`. If any row already exists for this match the whole transaction is a no-op. Protects against admin re-parse, parser-worker retry, and accidental duplicate enqueue.

### D10. Extend match_type enum, no new column

The existing `matches.match_type` enum (`premier` / `competitive` / `wingman`) gains one new value: `inhouse`. We considered a separate `matches.source` column (`premier` / `inhouse`) but rejected it as redundant: an inhouse demo has no Valve ranked mode (`m_iCompetitiveRankType` is unset), and a Valve-ingested demo always has one — so one column carries both pieces of information without conflation. The parser sets `match_type` to whichever value applies; downstream reads (feed, leaderboard, profile, match detail) filter on `match_type` with a single additional predicate. `inhouse_lobbies` remains as the sidecar entity holding pre-match state and team identity, linked via `inhouse_lobbies.match_id` once the demo arrives.

### D11. Single concurrency via partial unique index — no `inhouse_server` table

There is no `inhouse_server` table. The "future pool" framing from earlier drafts has been removed — there's no concrete plan for a pool, and yagni applies. The invariant "at most one inhouse lobby in flight" is enforced by a Postgres partial unique index:

```sql
CREATE UNIQUE INDEX inhouse_one_active_lobby
ON inhouse_lobbies ((true))
WHERE status IN ('pending', 'live');
```

Server config (host, RCON password, Deployment name, namespace) lives in env. Pod state is queried from the k8s API on demand. No DB row shadowing live server state.

If concurrent matches ever become a real need, the migration is straightforward (drop the partial index, add a `server_endpoint` column to `inhouse_lobbies`, run multiple Deployments by name) — but that's a future change, not preparation today.

### D12. Polymorphic feed envelope

The feed endpoint returns `{ items: [...], next_cursor: ... }`. Each item is `{ id, type, occurred_at, payload }`:

- `id` is a stable string (`premier_match:<match_id>`, `inhouse_match:<inhouse_lobbies.id>`) used as the React list key.
- `occurred_at` is the event time used for ordering across types.
- `type` is a string discriminator.
- `payload` is type-specific.

Frontend `FeedItemRegistry`:

```js
const REGISTRY = {
  premier_match: PremierMatchCard,
  inhouse_match: InhouseMatchCard,
  // future: ai_analysis: AiAnalysisCard,
};
```

Feed page maps each item to `REGISTRY[item.type] ?? UnknownItemCard`. Adding a new type = one entry + new card.

Backend: `app/services/feed.py` composes per-type helpers (one for premier, one for inhouse) and merges by `occurred_at`. Source filter prunes which helpers run. Keyset cursor on `(occurred_at DESC, id)`.

### D13. Match detail header: source-aware rendering, shared tabs

Premier keeps friends-on-the-right / friend-heavy-team-first layout. Inhouse renders team A on the left and team B on the right per `inhouse_lobbies` order with both rosters at equal weight; season name + "Inhouse" badge replace Premier rank/share-code.

Implementation: two header components — `PremierMatchHeader.jsx`, `InhouseMatchHeader.jsx` — dispatched by a `MatchHeader.jsx` shell that reads `match.source`. The six tabs are source-agnostic.

### D14. Inhouse match feed card: equal-weight team-vs-team

`InhouseMatchCard` shows team A and team B side by side, both 5-player rosters, final score, map, season name, date, up to two highlight teasers. No friend-perspective slicing. Friend filtering operates on inclusion (card appears if every selected friend is in either roster).

### D15. Match completion + scale-down: AND of series_end and demo upload

The cs2-server is **not** scaled down on `series_end` alone — matchzy uploads the demo after series_end, so the server must remain running until that POST completes. Scale-down fires when **both** events have been processed for a given lobby, in either order. We track this with two boolean columns on `inhouse_lobbies` (`series_end_received_at`, `demo_uploaded_at`); whichever event arrives second performs the scale-down inside the same transaction that records its timestamp, with a guard to ensure idempotency (don't re-scale on a duplicate event).

Trust the matchzy webhooks. A periodic sweep that times out pending/live rows older than 2h is deferred. If a webhook never arrives, the admin can manually cancel from the lobby page — that scales the Deployment to 0 unconditionally.

### D16. Demo storage uses the same bucket but a source-prefixed key

Premier demos live in S3 at `demos/<matchid>.dem.bz2`. Inhouse demos use `demos/inhouse-<matchzy-matchid>.dem.bz2` — **same bucket, same auth, same retention**, only the key prefix differs to keep premier/inhouse demos separately searchable. Parsing reads the demo by `matches.demo_key` regardless of source — the parser doesn't care about the key shape, only the URL.

### D17. UDP 27015 exposure

CS2 needs UDP 27015 reachable for friends to connect. In k8s:

- **Dev (k3d)**: bring up the cluster with `k3d cluster create clownify --port "27015:27015/udp@loadbalancer"` so k3d's built-in load balancer (servicelb / klipper-lb) forwards UDP 27015 from the host into the cluster. The cs2-server Service is `type: LoadBalancer` with `ports.protocol: UDP`.
- **Prod**: depends on the cluster. Options: `LoadBalancer` Service (works on cloud providers that support UDP LBs), `NodePort` Service (host needs to know which node hosts the Pod), or `hostPort` on the Pod (single-node simplicity, manual port management). Documented per env.

`CS2_PUBLIC_HOST` is the externally reachable host the backend stamps into the connect string — whatever the operator configured for their cluster.

## Risks / Trade-offs

**[R1] k8s API drift** → the k8s `apps/v1` Deployment scale subresource is stable; the API will not break under us in any reasonable timeframe. Mitigation: pin the `kubernetes` Python client to a major version compatible with the cluster's k8s minor version; the migrate-dev-to-k8s prereq change documents the supported k8s version range.

**[R2] RBAC misconfiguration** → if the api ServiceAccount's Role binding is missing or wrong, lifecycle calls 403. Mitigation: the prereq change ships the RBAC manifests; this change's manifests reference the same ServiceAccount; integration tests cover the unprivileged-pod-can't-scale assertion.

**[R3] matchzy plugin churn** → matchzy is community-maintained and Valve's Source 2 protocol can drift. Mitigation: pin both the cs2-server image tag and the matchzy plugin release; document the upgrade procedure.

**[R4] Cold-start latency** → first scale-up after image rollout pulls the image (~5 GB compressed) plus the CS2 install (already on the PVC). Subsequent scales are ~30s. Mitigation: ImagePullPolicy IfNotPresent; document expected cold-start window in the lobby UI ("Starting server — ~60 seconds").

**[R5] UDP exposure** → 27015 must be reachable; cloud LBs vary in UDP support. Mitigation: documented per env. For dev, k3d's `--port "27015:27015/udp@loadbalancer"` handles it cleanly.

**[R6] 30 GB PVC** → the CS2 install needs persistent storage. Mitigation: documented as a hard requirement in the prereq + this change. The default PVC size is configurable; k3d's local-path provisioner accommodates it on Linux hosts with disk to spare.

**[R7] matchzy webhook reliability** → if the demo upload fails mid-stream, the match's parse won't trigger. Mitigation: matchzy retries; the api logs payload size + source on each request; admin can manually trigger re-ingest (deferred follow-on).

**[R8] No completion-timeout sweep** → matchzy crash mid-match would leave a lobby `live` forever. Mitigation: admin can cancel from the lobby page (which scales the Deployment to 0). Periodic sweep is a deliberate follow-on.

**[R9] ELO miscalibration in a small-N pool** → K=32 may bounce small-pool players. Mitigation: K is env-configurable. Glicko-2 deferred.

**[R10] Rating drift on re-parse outcome change** → idempotency guard pins the first parse's rating delta. Mitigation: warning surfaced to admin; manual DB intervention possible.

**[R11] Source filter UI on empty inhouse data** → selecting `inhouse` with no matches yet shows a blank page. Mitigation: explicit empty-state ("no inhouse matches yet — admins can create one from /admin/inhouse/lobbies/new").

**[R12] Premier path regression** → only Premier-touching changes are (a) the `match_type` enum extension (no rewriting of existing rows), (b) the polymorphic feed envelope (which still surfaces every Premier match as a `premier_match` item with the same payload), and (c) the post-parse rating step gated on `match_type = "inhouse"`. Integration tests cover both paths.

**[R13] Polymorphic feed regression on frontend** → existing Premier card behavior must be preserved when extracted. Mitigation: `PremierMatchCard` is a carve-out of today's render logic, not a rewrite; visual/interaction tests pin it.

**[R14] Season closure mid-match** → lobby created in X, X closes mid-game. Mitigation: `inhouse_lobbies.season_id` is stamped at creation; rating-update step targets that season. Edge cases tested.

## Migration Plan

1. **Prereq change `migrate-dev-to-k8s` lands first.** This change does not start until k3d + Tilt is the dev workflow and the prod cluster mirrors the same Service / Deployment shapes.
2. **Schema migration** (one Alembic revision):
   - Extend the existing `matches.match_type` enum to include `inhouse` (no new column; existing rows keep their Valve-mode values).
   - Create `inhouse_seasons`, `inhouse_lobbies`, `player_inhouse_rating`, `inhouse_rating_history` tables.
   - `player_inhouse_rating` PK is `(season_id, player_steam_id)`.
   - Add `UNIQUE INDEX inhouse_one_active_lobby ON inhouse_lobbies ((true)) WHERE status IN ('pending', 'live')`.
   - Add `UNIQUE (match_id, player_steam_id)` on `inhouse_rating_history`.
   - Add partial unique index `UNIQUE (true) WHERE ended_at IS NULL` on `inhouse_seasons` to enforce single active season.
3. **K8s manifest for the cs2-server** is a single flat file `dev/k8s/cs2-server.yaml` (matching the prereq's flat-no-kustomize layout): Deployment (replicas: 0), PVC for the install, ClusterIP Service for RCON, LoadBalancer Service for UDP 27015 (the one carve-out documented in the prereq spec), Role + RoleBinding granting the prereq's `clownify-api` ServiceAccount the scale permission within the `clownify` namespace. All resources in the existing `clownify` namespace — no new namespace.
4. **Backend code** lands behind a `Settings.is_inhouse_runnable` gate (true iff `CS2_RCON_PASSWORD` + `MATCHZY_WEBHOOK_SECRET` + `CS2_PUBLIC_HOST` are set AND the in-cluster ServiceAccount token is mountable). When missing, the UI's "New inhouse lobby" affordance is disabled with a tooltip.
5. **Feed refactor** is internal: the existing `/api/feed` endpoint's response shape changes from a flat list of match objects to the typed-items envelope. Frontend updates in the same change. No external API consumers to version against.
6. **No data migration of stats**. Inhouse ratings only exist within a season; the first season starts with everyone at 1000.
7. **Rollback**: drop the four new tables; revert the feed endpoint; remove the k8s manifest. The `match_type` enum still carries the `inhouse` value (Postgres can't easily drop an enum value once added), but no inhouse rows exist, so nothing references it. Premier path is untouched.

## Open Questions

- **Map pool source of truth**: `INHOUSE_MAP_POOL` env list for now (`de_mirage`, `de_inferno`, `de_anubis`, `de_nuke`, `de_ancient`, `de_dust2`, `de_overpass`). A config table is overkill for a 10-person league.
- **UDP Service type in prod**: prod manifests live in the separate prod-manifests repo. The dev manifest in `dev/k8s/cs2-server.yaml` uses LoadBalancer because k3d's klipper-lb routes the pre-mapped UDP 27015 host port to it.
- **Connect-info recipient list**: should non-selected friends see the connect string after the lobby starts (so a sub can fill in)? Hidden from non-selected players for now; easy to relax later.
- **Rating display precision**: integer-only for display (round half to even); deltas signed (`+12` / `-7`). Settled.
- **Cold-start expected latency**: 30s typical, 90s default timeout. Real numbers will inform whether we tune.
- **Past-season leaderboard "all-time"**: cross-season aggregation deferred. Past seasons are queryable individually.
