## Why

Production runs on Kubernetes; dev runs on docker-compose. Two different orchestrators mean two code paths for anything that talks to the runtime — env injection, service discovery, healthchecks, scaling, secret delivery, file mounts. Drift between the two surfaces is an open invitation for bugs that only show up in prod (or only show up in dev). The upcoming `add-inhouse-league` change needs to scale a Deployment on demand to spin up a CS2 server; that's natural on k8s, ugly on compose, and we don't want a `if env == "dev"` switch in lifecycle code. Migrating dev to k8s now removes the drift before it bites.

**Scope is dev only.** Production manifests live in a separate repo. This repo carries dev manifests and the dev inner-loop tooling — nothing more.

## What Changes

- **k3d as the local cluster.** `make cluster` creates a single-node k3s-in-docker cluster with a built-in local image registry. The command pre-maps UDP 27015 at cluster-create time so the upcoming `add-inhouse-league` change can expose the CS2 server without forcing a cluster recreate; no other host-port mappings are needed (Tilt port-forwards handle them dynamically).
- **Tilt as the dev loop.** Replaces `docker compose up`. Tilt builds images against the k3d registry, applies the manifests, attaches file-sync watchers for hot reload, exposes per-service `port_forwards`, and surfaces a unified log/status UI at `localhost:10350`. `make up` → `tilt up`; `make down` → `tilt down`.
- **Flat manifests under `dev/k8s/`.** One YAML file per service (Deployment + Service + PVC + ServiceAccount bundled per file with `---` separators). No `base/`, no overlays, no kustomize. Tilt applies the directory directly via `k8s_yaml(listdir('dev/k8s'))`.
- **All eight existing services move to k8s.** postgres (Deployment + PVC), api (Deployment), ingest-worker (Deployment), parser-worker (Deployment with 3 replicas), gc-bridge (Deployment), frontend (Deployment), seaweedfs (Deployment + PVC). The compose `migrate` service becomes a Kubernetes `Job` whose completion gates the other Deployments via Tilt's `resource_deps`. All Services are `ClusterIP`; host access is via Tilt `port_forwards` (which uses `kubectl port-forward` under the hood).
- **One shared Python image** `clownify-py` (Dockerfile under `backend/`) used by api / ingest-worker / parser-worker / migrate Job — preserving the existing compose-shared-image pattern. Per-Deployment `command:` overrides set the entrypoint.
- **`.env` stays the source of truth.** Tilt regenerates a single k8s `Secret` (`clownify-env`) from `.env` on every Tilt run via `kubectl create secret --from-env-file=.env --dry-run=client | kubectl apply`. All Deployments load env via `envFrom: secretRef: clownify-env`. Service-name overrides that compose did inline (`DATABASE_URL`, `GC_BRIDGE_URL`, `S3_ENDPOINT_URL`) move into per-Deployment env on the manifest with cluster DNS hostnames (`postgres.clownify.svc.cluster.local`, etc.).
- **Per-service ServiceAccounts.** `clownify-api`, `clownify-parser-worker`, `clownify-ingest-worker`, `clownify-gc-bridge`, `clownify-frontend`, `clownify-migrate`, `clownify-postgres`, `clownify-seaweedfs`. This change creates them and binds them to **no Roles** — they exist as the RBAC scaffolding that `add-inhouse-league` will hang permissions off of (specifically, granting `clownify-api` the right to scale Deployments in the inhouse namespace).
- **Hot reload preserved (with one honest carve-out).** Tilt's `live_update`/`sync` mirrors today's bind-mount UX: api gets `backend/app` → `/app/app` with uvicorn `--reload`; gc-bridge gets `gc-bridge/src` → `/app/src` via `docker_build_with_restart` (the supported replacement for the deprecated `restart_container()`); frontend gets `frontend/src` → `/app/src` with vite HMR. Workers (parser/ingest) share the `clownify-py` image with api/migrate and override `command:` per Deployment, which means the `restart_process` extension can't supervise their entrypoint without breaking the other workloads. They sync along with api but won't restart automatically — developer triggers a rollout via the Tilt UI (`tilt trigger parser-worker`) or `kubectl rollout restart` when they edit worker code. Same as compose's documented gotcha, but mechanism is now an explicit trigger instead of an implicit Pod restart.
- **Makefile rewritten as a thin shell over `kubectl` + `tilt`.** Same target names (`make up`, `make down`, `make logs`, `make migrate`, `make migration`, `make check`, `make db`, `make seed`, `make maps`) so developer muscle memory continues to work. Implementations move from `docker compose ...` to `kubectl exec` / `tilt trigger`.
- **PVC strategy.** postgres data and seaweedfs data both live on PVCs that survive `tilt down`. `make clean` deletes the cluster (and thus the PVCs) — the only path that wipes data, matching today's `make clean` semantics.

## Capabilities

### New Capabilities

- `infrastructure`: defines the **dev** runtime substrate. Specifies the cluster bootstrap (k3d), the dev inner-loop tool (Tilt), flat manifest layout, env/secret handling, hot-reload behavior, and the per-service ServiceAccount scaffolding that future capabilities hang RBAC off of.

### Modified Capabilities

_None._ The existing four capabilities (`match-ingest`, `match-analysis`, `web-ui`, `auth-and-friends`) describe user-facing behavior; this change does not alter any of it. Premier ingest, parsing, the SPA, sign-in, friend onboarding — all unchanged.

## Impact

- **Repository**: new `dev/k8s/` flat directory (one YAML per service); new `Tiltfile` at repo root; new `scripts/cluster-up.sh` + `scripts/check-dev-prereqs.sh`; rewritten `Makefile`; `docker-compose.yml` deleted outright (no `legacy/` shim — `git revert` if a rollback is ever needed). `seaweedfs/s3config.json` is folded into a ConfigMap manifest and the standalone file is deleted. No code changes under `backend/`, `frontend/`, or `gc-bridge/` except for the small Dockerfile cleanups called out below.
- **Production manifests are out of scope for this repo.** They live elsewhere. This change ships no `overlays/prod/`, no production secrets handling, no ingress templates.
- **Database**: no schema changes. The Postgres data on existing developers' machines is in a compose-managed named volume and will NOT transfer automatically — developers run `make clean` + re-seed. Documented.
- **External dependencies**: new dev-machine prerequisites are `k3d` (≥ 5.6), `kubectl` (≥ 1.28), `tilt` (≥ 0.33). docker is still required (k3d runs on it). All three installable per-platform; README documents the install one-liners.
- **Env vars**: no new env vars added. The existing `.env` keys carry over. Inline compose overrides move to per-Deployment env in the manifests with cluster DNS hostnames replacing service-name hostnames; the `.env` defaults for host-targeted use (e.g., when running scripts on the host against a port-forwarded postgres) keep working.
- **Backend code changes**: a small Dockerfile cleanup — the Python image's entrypoint must be overridable via the Pod spec's `command:` field. Today's image is built once and run with different `command:` strings via compose; the same pattern works in k8s. No app-code refactor.
- **Frontend code changes**: none. Vite served the same way; HMR works the same way.
- **gc-bridge code changes**: none. The bind-mount UX (`gc-bridge/src` → `/app/src`) is replicated by Tilt sync.
- **Developer UX**: `make up` still brings the stack up; the first run downloads the k3d image + creates the cluster (~30s) before pulling other images. Subsequent `make up`s are fast. Cluster lifecycle is explicit (`make cluster` / `make clean`) so the runtime can be torn down and recreated cheaply.
- **CI/CD**: explicitly out of scope. Existing CI continues to use whatever it uses today; CI migration is a follow-on if needed.
- **Out of scope (deferred to later changes)**: production manifests / overlays (they're in another repo); production cluster provisioning; CI/CD rewrites; HPA / pod autoscaling; service mesh; NetworkPolicy / pod security; External Secrets / sealed-secrets / SOPS; replacing seaweedfs with cloud S3; auto-migrating existing compose Postgres data into the new PVC (developers re-seed).
