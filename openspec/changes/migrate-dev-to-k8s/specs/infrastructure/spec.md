## ADDED Requirements

### Requirement: Single-command dev cluster bootstrap

The repository SHALL include a `Makefile` target `make cluster` that creates a local k3d cluster named `clownify` with a built-in image registry. The cluster creation SHALL pre-map UDP port 27015 to the cluster's load balancer (forward-looking infrastructure for the future cs2-server Deployment in `add-inhouse-league`) but SHALL NOT pre-map any other host ports — Tilt port-forwards handle dynamic host access for the existing services. The target SHALL be idempotent — re-running on an already-existing cluster SHALL be a no-op success. The target SHALL fail with a clear error if `k3d` is not installed.

#### Scenario: First-time bootstrap
- **WHEN** a developer runs `make cluster` on a machine with k3d installed and no `clownify` k3d cluster
- **THEN** a single-node k3s cluster named `clownify` exists, a local container registry is created, and UDP 27015 is mapped on the load balancer

#### Scenario: Bootstrap when cluster already exists
- **WHEN** the developer runs `make cluster` and the `clownify` cluster already exists
- **THEN** the target exits 0 without modifying the cluster

#### Scenario: Bootstrap without k3d installed
- **WHEN** the developer runs `make cluster` and `k3d` is not on `PATH`
- **THEN** the target exits non-zero with an error message identifying the missing tool and a pointer to the install documentation

### Requirement: Tilt-driven dev inner loop

The repository SHALL include a `Tiltfile` at the project root. Running `tilt up` (invoked via `make up`) SHALL build the application images against the k3d registry, apply the manifests from `dev/k8s/` to the `clownify` namespace, attach file-sync watchers for hot reload, set up `port_forwards` mapping host ports to ClusterIP Services (api 8000, frontend 5173, postgres 5432, seaweedfs 8333, gc-bridge 9001), and surface a unified status/log UI at `http://localhost:10350`. `tilt down` (invoked via `make down`) SHALL stop the watchers and terminate Pods cleanly while leaving the cluster and all PVCs intact.

#### Scenario: tilt up brings the stack online
- **WHEN** the developer runs `make up` against an existing `clownify` cluster
- **THEN** all application Deployments (postgres, api, ingest-worker, parser-worker × 3 replicas, gc-bridge, frontend, seaweedfs) reach Ready, the migrate Job completes successfully, the Tilt UI is accessible at `http://localhost:10350`, and `curl http://localhost:8000/api/health` returns 200 via Tilt's port-forward

#### Scenario: tilt up before the cluster exists
- **WHEN** the developer runs `make up` and the `clownify` k3d cluster does not exist yet
- **THEN** `make up` invokes `make cluster` first (or fails with a clear message instructing the developer to run `make cluster`); after the cluster exists, the stack comes online normally

#### Scenario: tilt down preserves data
- **WHEN** the developer runs `make down` and then `make up` again
- **THEN** the postgres data and seaweedfs data are intact from the previous run; the migrate Job is a no-op because the schema is already up to date

### Requirement: Flat manifest layout under dev/k8s/

The repository SHALL organize Kubernetes manifests under `dev/k8s/` as a flat directory: one file per service, with each file bundling the Deployment (or Job), Service (if applicable), PVC (if applicable), and ServiceAccount separated by `---` document markers. There SHALL be no `base/` directory, no overlays, and no kustomize layering — production manifests live in a separate repository and are not the concern of this codebase.

#### Scenario: Flat directory layout
- **WHEN** an engineer inspects `dev/k8s/`
- **THEN** the directory contains one YAML file per service (`namespace.yaml`, `postgres.yaml`, `seaweedfs.yaml`, `api.yaml`, `ingest-worker.yaml`, `parser-worker.yaml`, `migrate.yaml`, `gc-bridge.yaml`, `frontend.yaml`) and no `base/` or `overlays/` subdirectories

#### Scenario: Manifests apply directly with kubectl
- **WHEN** an engineer runs `kubectl apply -f dev/k8s/` against the `clownify` cluster
- **THEN** every resource is created/updated; no kustomize build step is required

#### Scenario: Core stack Services are ClusterIP
- **WHEN** an engineer reads the Service definitions for the eight workloads delivered by this change (postgres, seaweedfs, api, ingest-worker, parser-worker, migrate, gc-bridge, frontend)
- **THEN** every Service uses `type: ClusterIP` (no LoadBalancer, no NodePort, no Ingress); host access is the Tilt port-forwards' responsibility. Follow-on changes MAY introduce non-ClusterIP Services for workloads that cannot be exposed via `kubectl port-forward` (notably UDP), but SHALL document the carve-out in their own spec.

### Requirement: Shared Python image for api/migrate/workers

The four Python workloads (`api`, `migrate` Job, `ingest-worker`, `parser-worker`) SHALL run from a single image `clownify-py` built from `backend/Dockerfile`. Each workload's Pod spec SHALL set its `command:` to the appropriate entrypoint (`uvicorn …`, `alembic upgrade head`, `python -m app.workers.ingest_worker`, `python -m app.workers.parser_worker`). The image SHALL be built once per `tilt up` (cached on file content changes) and pushed to the k3d registry.

#### Scenario: Image built once, referenced four times
- **WHEN** the developer runs `make up`
- **THEN** `tilt up` builds the `clownify-py` image one time; the api, migrate Job, ingest-worker, and parser-worker Deployments/Job all reference the same image digest

#### Scenario: Per-workload entrypoint override
- **WHEN** the manifests are applied
- **THEN** the api Pod runs `uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`, the migrate Job runs `alembic upgrade head`, the ingest-worker Pod runs `python -m app.workers.ingest_worker`, the parser-worker Pod runs `python -m app.workers.parser_worker` — each command set in the Pod spec rather than baked into the image

### Requirement: .env-derived Secret loads into every workload

Tilt SHALL regenerate a Kubernetes `Secret` named `clownify-env` in the `clownify` namespace from the project-root `.env` file on every `tilt up` (and on `.env` change while Tilt is running) via `kubectl create secret generic clownify-env --from-env-file=.env --dry-run=client -o yaml | kubectl apply -n clownify -f -`. Every application Deployment and the migrate Job SHALL load environment variables via `envFrom: secretRef: name=clownify-env`. Per-Deployment env on the manifests SHALL set the cluster-DNS overrides (`DATABASE_URL` → `postgres.clownify.svc.cluster.local`, `GC_BRIDGE_URL` → `http://gc-bridge.clownify.svc.cluster.local:9001`, `S3_ENDPOINT_URL` → `http://seaweedfs.clownify.svc.cluster.local:8333`).

#### Scenario: Edit to .env propagates to a running stack
- **WHEN** the developer edits `.env` while `tilt up` is running
- **THEN** Tilt regenerates the `clownify-env` Secret, restarts the affected Deployments (so the new env is picked up), and the developer sees the change reflected without needing to re-run `tilt up`

#### Scenario: Cluster-DNS overrides win over .env defaults
- **WHEN** an application reads `DATABASE_URL` from its environment
- **THEN** the value is `postgresql+psycopg://clownify:clownify@postgres.clownify.svc.cluster.local:5432/clownify` (set on the Deployment), not whatever host-targeted default is in `.env`

#### Scenario: Missing .env
- **WHEN** the developer runs `make up` and `.env` does not exist
- **THEN** `tilt up` fails fast with an error message identifying the missing file and pointing at `.env.example`

### Requirement: Hot reload for api, gc-bridge, and frontend

Tilt SHALL configure live-update for the three services that ship dev servers with reload support:

- **api**: Tilt SHALL sync `./backend/app` into the Pod's `/app/app`; uvicorn `--reload` (set in the Pod's `command:`) SHALL pick up Python source changes without container restart.
- **gc-bridge**: Tilt SHALL sync `./gc-bridge/src` into the Pod's `/app/src` and `restart_container()` after sync (matching today's bind-mount + manual-restart UX).
- **frontend**: Tilt SHALL sync `./frontend/src` into the Pod's `/app/src`; vite HMR SHALL pick up changes without container restart.

Worker services (`ingest-worker`, `parser-worker`) SHALL NOT auto-reload — Tilt SHALL trigger `restart_container()` on Python changes in `./backend/app` for these Pods, mirroring today's documented gotcha.

#### Scenario: api code edit visible without restart
- **WHEN** the developer saves a change to `backend/app/api/feed.py` while `tilt up` is running
- **THEN** Tilt syncs the file into the api Pod within seconds; uvicorn re-imports the module; a subsequent request to `/api/feed` reflects the change with no Pod restart

#### Scenario: parser-worker code edit triggers Pod restart
- **WHEN** the developer saves a change to `backend/app/analysis/parser.py`
- **THEN** Tilt restarts the parser-worker Pod (all 3 replicas) and the worker re-imports the module on next claim

#### Scenario: frontend HMR works
- **WHEN** the developer saves a change to `frontend/src/pages/Feed.jsx`
- **THEN** Tilt syncs the file into the frontend Pod; vite HMR updates the browser in place without a full reload

### Requirement: Per-service ServiceAccounts as RBAC scaffolding

Every application workload SHALL run under a dedicated ServiceAccount in the `clownify` namespace: `clownify-api`, `clownify-parser-worker`, `clownify-ingest-worker`, `clownify-gc-bridge`, `clownify-frontend`, `clownify-migrate`, `clownify-postgres`, `clownify-seaweedfs`. The manifests SHALL create the ServiceAccounts. This change SHALL NOT bind any ServiceAccount to a Role — future changes attach RBAC as needed.

#### Scenario: ServiceAccount per workload
- **WHEN** the manifests are applied
- **THEN** `kubectl get sa -n clownify` lists all eight ServiceAccounts and each Deployment's Pod spec references its corresponding ServiceAccount by name

#### Scenario: No Roles bound by default
- **WHEN** an engineer runs `kubectl get rolebinding,role -n clownify`
- **THEN** the output is empty (no Roles or RoleBindings created by this change)

#### Scenario: Default RBAC denies cluster operations
- **WHEN** the api Pod attempts (in a test) to patch `deployments/scale` against any Deployment
- **THEN** the k8s API rejects the request with HTTP 403 because no Role is bound

### Requirement: migrate Job gates dependent Deployments

The `migrate` workload SHALL be a Kubernetes `Job` (not a Deployment) running `alembic upgrade head`. Tilt SHALL set `resource_deps=['postgres']` on the migrate Job and `resource_deps=['migrate']` on the api / ingest-worker / parser-worker resources so Pods do not start until the schema is current. The Job SHALL be re-runnable on every `tilt up` — Alembic is idempotent when the schema is already at head.

#### Scenario: Migration runs once per tilt up
- **WHEN** the developer runs `make up`
- **THEN** Tilt waits for postgres to be Ready, runs the migrate Job, waits for the Job to reach `Complete`, then starts api / ingest-worker / parser-worker

#### Scenario: Migration failure blocks dependent Deployments
- **WHEN** the migrate Job fails (alembic exits non-zero)
- **THEN** api / ingest-worker / parser-worker remain not-started; Tilt UI shows the migrate failure prominently; the developer fixes the issue and `tilt trigger migrate` re-runs the Job

#### Scenario: Idempotent re-run
- **WHEN** the migrate Job runs against a database already at head
- **THEN** `alembic upgrade head` is a no-op and exits 0; dependent Deployments proceed

### Requirement: PVC-backed data survival across tilt down

Postgres and seaweedfs data SHALL persist on PersistentVolumeClaims in the `clownify` namespace. `make down` (i.e., `tilt down`) SHALL NOT delete PVCs. Only `make clean` (which deletes the k3d cluster) SHALL discard the PVCs along with the cluster.

#### Scenario: Data survives a tilt down/up cycle
- **WHEN** the developer seeds data via `make seed`, then runs `make down`, then `make up`
- **THEN** the seeded data is still present in postgres after the new `tilt up` completes

#### Scenario: make clean wipes data
- **WHEN** the developer runs `make clean`
- **THEN** the `clownify` k3d cluster is deleted, the local registry is deleted, all PVCs are gone, and `make up` would start from a blank slate

### Requirement: Makefile target names preserved

The post-migration `Makefile` SHALL preserve the existing target names so developer muscle memory continues to work: `make up`, `make down`, `make clean`, `make logs`, `make migrate`, `make migration`, `make check`, `make db`, `make seed`, `make maps`. The implementations move from `docker compose` to `kubectl exec` / `tilt trigger` / `tilt up`, but the target names and their externally-observable behavior SHALL match the pre-migration semantics. Additive targets `make cluster` and `make cluster-delete` MAY be introduced to expose cluster lifecycle explicitly.

#### Scenario: make logs
- **WHEN** the developer runs `make logs s=api`
- **THEN** the command tails the api Pod's stdout/stderr; running `make logs` with no `s=` argument tails all application Pods' logs

#### Scenario: make migration
- **WHEN** the developer runs `make migration name=add_inhouse_lobbies`
- **THEN** the command invokes Alembic's autogenerate inside the api Pod and the new revision file ends up on the developer's host filesystem (via Tilt's bidirectional sync or a `kubectl cp` step)

#### Scenario: make check
- **WHEN** the developer runs `make check`
- **THEN** the command executes `ruff check app && mypy && pytest -v` inside the api Pod and `npm test` inside the gc-bridge Pod, returning non-zero on the first failure

#### Scenario: make db
- **WHEN** the developer runs `make db`
- **THEN** the command opens an interactive psql session against the postgres Pod (via `kubectl exec -it`)
