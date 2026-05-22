## Context

Clownify today runs eight services in docker-compose: postgres, a one-shot migrate runner, api, ingest-worker, parser-worker (×3), seaweedfs (S3-compatible store), gc-bridge (Node sidecar for Steam GC), and frontend. Production runs on Kubernetes (manifests live in a separate repo). Two orchestrators mean two runtime surfaces — env injection, service discovery, healthchecks, scaling, secret delivery, volume mounts — and every cross-cutting feature is at risk of doing something subtly different in each.

The trigger for this change is the upcoming `add-inhouse-league` work: it needs to scale a Deployment 0↔1 on demand to spin a CS2 server up and down. That's natural on k8s and ugly on compose. Rather than write a Docker-SDK code path that's only used in dev, we move dev to k8s now so the inhouse-league lifecycle module talks to one API in both envs.

This change is purely substrate. The Premier ingest flow, the parsing pipeline, the SPA, sign-in, friend onboarding, and the database schema are untouched. **Production manifests are out of scope** — they're a separate repo, separately maintained.

## Goals / Non-Goals

**Goals**

- One orchestrator everywhere. The api Pod's environment, service discovery, secret loading, and healthcheck semantics in dev match the prod cluster.
- A `make up` that takes a developer from "fresh checkout" to "stack running on localhost" in one command (after a one-time `make cluster`).
- Hot reload for api / gc-bridge / frontend that matches today's compose-bind-mount UX.
- Per-service ServiceAccounts so future RBAC (notably `add-inhouse-league`) attaches without re-shaping every Deployment.
- Minimal manifest sprawl. One YAML per service, no kustomize, no overlays, no template engines.

**Non-Goals**

- Any production manifests, overlays, or deployment recipes. Prod manifests live in another repo.
- Provisioning prod clusters or cloud infrastructure.
- Migrating CI/CD pipelines.
- Replacing seaweedfs (we carry over the existing dev S3 choice).
- Migrating existing developers' compose Postgres data into the new PVC. Developers re-seed.
- Implementing HPA, NetworkPolicies, service mesh, or pod security standards.
- Adding new env vars or changing any application code beyond the small Dockerfile entrypoint cleanup.

## Decisions

### D1. k3d for the local cluster

k3d wraps k3s (a lightweight upstream-compatible Kubernetes distribution) in docker. One command brings up a single-node cluster in ~10 seconds. Built-in:

- A local image registry (`--registry-create clownify-registry`) so Tilt-built images don't need to push to a remote registry for the cluster to pull them.
- A built-in load balancer (klipper-lb / servicelb) that accepts UDP, important for the future cs2-server exposure on UDP 27015.
- Local-path-provisioner for PVCs (no manual storage class setup).

**Kubeconfig handling.** `scripts/cluster-up.sh` passes `--kubeconfig-switch-context=false` so that `make cluster` doesn't silently retarget the developer's active kubectl context. The new `k3d-clownify` entry is still merged into `~/.kube/config` (the default `--kubeconfig-update-default=true` is unchanged), so ad-hoc `kubectl --context=k3d-clownify ...` works. The Makefile pins `kubectl --context=k3d-clownify` on every kubectl invocation, and wraps each `tilt` invocation with `KUBECONFIG="$(k3d kubeconfig write clownify)"` (a per-cluster file with the right current-context baked in) so `tilt up` doesn't depend on — or mutate — the user's main kubeconfig either.

**Alternatives considered:**

- **kind**: closer to "vanilla k8s", slightly heavier on cold boot. The k3s↔upstream difference doesn't show up at our scale.
- **minikube**: VM-driver default, slower cold boot.
- **Docker Desktop Kubernetes**: only available on Docker Desktop, which the user (Linux) doesn't use.

### D2. Tilt for the dev inner loop

Tilt is the de-facto choice for Kubernetes dev-loop UX. The Tiltfile is a Starlark file declaring resources, images, and live-update rules. Once `tilt up` is running, Tilt:

- Builds container images on file change (locally, against the k3d registry).
- Syncs source files directly into running Pods for services that support in-process reload (api uvicorn, frontend vite).
- Restarts containers for services that don't (workers, gc-bridge).
- Streams every Pod's logs into one UI at `http://localhost:10350`.
- Manages port-forwards so `localhost:8000` reaches the api ClusterIP Service.
- Tracks dependencies between resources (`resource_deps=['postgres']` on the migrate Job; `resource_deps=['migrate']` on api).

### D3. Flat manifests under `dev/k8s/`, no kustomize

Manifests live under `dev/k8s/` as one file per service:

```
dev/k8s/
  namespace.yaml
  postgres.yaml          # Deployment + Service + PVC + ServiceAccount
  seaweedfs.yaml         # Deployment + Service + PVC + ServiceAccount + ConfigMap
  api.yaml               # Deployment + Service + ServiceAccount
  ingest-worker.yaml     # Deployment + ServiceAccount
  parser-worker.yaml     # Deployment + ServiceAccount (replicas: 3)
  migrate.yaml           # Job + ServiceAccount
  gc-bridge.yaml         # Deployment + Service + ServiceAccount
  frontend.yaml          # Deployment + Service + ServiceAccount
```

Each file groups its resources with `---` document separators. Tilt applies the directory via `k8s_yaml(listdir('dev/k8s'))`. Developers can also `kubectl apply -f dev/k8s/` directly to bypass Tilt.

No kustomize, no `base/` + `overlays/`. Production manifests live in a different repo and don't share this directory's structure.

**Why one-file-per-service over fully split (per-resource files):**

- Each file is a complete unit ("the postgres setup") that can be read top-to-bottom without flipping between directories.
- Fewer files to grep through.
- The `---` separators keep YAML still grep-friendly.

**Why no kustomize:**

- The only second variant we'd build is the prod overlay, which is out of scope.
- The Secret-from-`.env` pattern is handled by a Tilt `local_resource` invoking `kubectl create secret`, not by a kustomize `secretGenerator`.
- Less indirection. `cat dev/k8s/api.yaml` is the api Deployment, no overlay logic to chase.

### D4. Image strategy: one Python image, two single-purpose images

The Python image (`clownify-py`) is shared by four workloads (api, migrate Job, ingest-worker, parser-worker) — preserving the existing compose pattern. Each workload's k8s `command:` field sets the entrypoint:

| Workload | command |
| --- | --- |
| api | `["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]` |
| migrate Job | `["alembic", "upgrade", "head"]` |
| ingest-worker | `["python", "-m", "app.workers.ingest_worker"]` |
| parser-worker | `["python", "-m", "app.workers.parser_worker"]` |

`gc-bridge` and `frontend` have their own images. The frontend dev image runs `npm run dev -- --host 0.0.0.0` (we don't ship a prod frontend image here — that's in the other repo).

Tilt's `docker_build(...)` builds each image once per relevant source change. The shared `clownify-py` image is referenced by four Deployments/Job via the same image name; Tilt rebuilds once and the four resources pick up the new digest on next sync.

### D5. .env → Secret, regenerated on every Tilt run

The `.env` at repo root stays the source of truth. Tilt regenerates a Kubernetes Secret on every run:

```python
# In the Tiltfile
local_resource(
    'clownify-env-secret',
    cmd='kubectl create secret generic clownify-env --namespace clownify --from-env-file=.env --dry-run=client -o yaml | kubectl apply -f -',
    deps=['.env'],
    auto_init=True,
)
```

Every Deployment loads env via:

```yaml
envFrom:
  - secretRef:
      name: clownify-env
env:
  # Cluster-DNS overrides (replaces compose's inline overrides)
  - name: DATABASE_URL
    value: postgresql+psycopg://clownify:clownify@postgres.clownify.svc.cluster.local:5432/clownify
  - name: GC_BRIDGE_URL
    value: http://gc-bridge.clownify.svc.cluster.local:9001
  - name: S3_ENDPOINT_URL
    value: http://seaweedfs.clownify.svc.cluster.local:8333
```

Tilt restarts Deployments on Secret content change (via the resource dependency on `clownify-env-secret`) so `.env` edits propagate without a manual rebuild.

The cluster-DNS overrides replace the compose-inline overrides one-for-one. Service names map directly to cluster DNS, so `gc-bridge` → `gc-bridge.clownify.svc.cluster.local`.

### D6. Per-service ServiceAccounts, no Roles attached

Every workload gets its own ServiceAccount (`clownify-api`, `clownify-parser-worker`, …, `clownify-postgres`). This change creates them but binds NO Roles. Future changes add RBAC.

Why per-workload (and not one shared `default` SA):

- Future RBAC needs the granularity. `add-inhouse-league` grants the api SA `patch deployments/scale` in the `clownify` namespace. Granting that to a shared SA would over-privilege parser-worker, gc-bridge, etc.
- It's free: ServiceAccount objects are tiny and unprivileged by default.

The manifests define the ServiceAccounts inline in each service's YAML file; each Deployment references its SA via `spec.template.spec.serviceAccountName`.

### D7. migrate as a Job, not a sidecar / initContainer

The `migrate` workload is a Kubernetes `Job` (not a Deployment, not an initContainer on another Pod). Rationale:

- Job semantics are exactly right: run once, exit 0 on success, fail loudly on error.
- Tilt waits for Jobs to reach `Complete` before starting `resource_deps`. The api / ingest-worker / parser-worker Deployments depend on the migrate Job in the Tiltfile, mirroring compose's `service_completed_successfully`.
- A Job stays in the API after completion (until garbage-collected by TTL), so the developer can `kubectl logs job/clownify-migrate` to see what ran.

The Job's image is `clownify-py` with `command: ["alembic", "upgrade", "head"]`. Re-running on every `tilt up` is idempotent because Alembic is.

### D8. Hot reload via Tilt sync + uvicorn / vite

For services that ship in-process reload (api uvicorn, frontend vite), Tilt syncs source files directly into the running Pod without rebuilding the image:

```python
docker_build(
    'clownify-py',
    context='./backend',
    live_update=[
        sync('./backend/app', '/app/app'),
        run('pip install -r requirements.txt', trigger=['./backend/requirements.txt']),
    ],
)
```

For api the uvicorn `--reload` flag picks up changes once the file is synced.

For parser/ingest workers (same `clownify-py` image, different `command:` overrides on each Deployment), there is no automatic restart on sync. The `restart_process` extension would bake a single entrypoint into the image, which conflicts with our four different per-workload commands; `restart_container()` would have worked but is deprecated for k8s resources. The developer triggers a rollout explicitly when they want fresh worker code — via the Tilt UI button or `kubectl rollout restart deploy/parser-worker deploy/ingest-worker`. The trade-off is intentional: shared-image build cost stays low, the deprecation warning stays away, and the workers' "don't auto-reload" gotcha is documented (same gotcha as compose).

For gc-bridge, Tilt uses the `restart_process` extension (`docker_build_with_restart` with `entrypoint=['node', 'src/server.js']`). On `gc-bridge/src` sync, the supervisor re-execs the process inside the container — matching today's bind-mount + manual-restart UX without restarting the whole Pod.

For frontend, Tilt syncs `frontend/src`; vite HMR handles the rest.

### D9. PVC lifecycle: survives tilt down, dies with cluster

PostgreSQL data and seaweedfs data both live on PVCs. `tilt down` deletes Deployments and Pods but leaves PVCs intact. `make clean` (which deletes the k3d cluster) deletes PVCs along with the cluster.

This matches today's compose semantics: `make down` (preserves data) vs `make clean` (wipes data). The contract is the same; the mechanism is the cluster lifecycle instead of named-volume lifecycle.

### D10. ClusterIP everywhere; host exposure via Tilt port_forwards

Every Service is `ClusterIP`. Host access in dev is via Tilt's `k8s_resource(..., port_forwards='8000:8000')`, which uses `kubectl port-forward` under the hood. Developers `curl http://localhost:8000` and Tilt routes it to the api Pod.

Why ClusterIP + port_forwards over LoadBalancer Services on klipper-lb:

- No host-port mappings need to be declared at `k3d cluster create` time. Adding or changing a forward is just an edit to the Tiltfile.
- LoadBalancer Services on klipper-lb would require both the `--port` flag at cluster create AND `type: LoadBalancer` in every manifest. That couples the manifest to the dev env. ClusterIP keeps manifests env-agnostic (matching what prod likely uses anyway).
- The Tilt UI shows the active port-forwards next to each resource, so the dev knows what's reachable on what host port without consulting the manifest.

The one exception is UDP 27015 (forward-looking for the inhouse change): kubectl port-forward does NOT support UDP, so we pre-map it at cluster create time with `--port "27015:27015/udp@loadbalancer"`. The inhouse change's cs2-server Service will be `type: LoadBalancer` for that one port. Everything else stays ClusterIP + Tilt port_forward.

### D11. Makefile preserves all today's target names

The post-migration `Makefile` is a thin shell over `tilt`, `kubectl`, and `k3d`. Target names match today's: `make up`, `make down`, `make clean`, `make logs`, `make migrate`, `make migration`, `make check`, `make db`, `make seed`, `make maps`. Implementations:

| Target | Implementation |
| --- | --- |
| `make cluster` | `k3d cluster list \| grep -q clownify \|\| k3d cluster create clownify --registry-create clownify-registry --port "27015:27015/udp@loadbalancer"` |
| `make up` | `make cluster && tilt up` |
| `make down` | `tilt down` |
| `make clean` | `tilt down && k3d cluster delete clownify` |
| `make logs` (no arg) | `kubectl logs -f -n clownify -l app.kubernetes.io/part-of=clownify --tail=200` (or open Tilt UI) |
| `make logs s=api` | `kubectl logs -f -n clownify deploy/api --tail=200` |
| `make migrate` | `tilt trigger migrate` (forces re-run of the migrate Job) |
| `make migration name=X` | `kubectl exec -n clownify deploy/api -- alembic revision --autogenerate -m "X"`; the new revision file lands on the host via Tilt's bidirectional sync (or a `kubectl cp` step in the target) |
| `make check` | `kubectl exec -n clownify deploy/api -- sh -c "ruff check app && mypy && pytest -v" && kubectl exec -n clownify deploy/gc-bridge -- npm test` |
| `make db` | `kubectl exec -it -n clownify deploy/postgres -- psql -U clownify -d clownify` |
| `make seed CFG=...` | `kubectl exec -n clownify deploy/api -- python /app/scripts/seed_dev.py /app/scripts/$(notdir $(CFG)) $(FLAGS)` |
| `make maps` | `kubectl exec -n clownify deploy/api -- awpy get maps` writing to a Tilt-synced path that lands in `frontend/public/maps/` on the host |

## Risks / Trade-offs

**[R1] Tilt learning curve** → Developers used to compose need to learn the Tilt UI and Tiltfile syntax. Mitigation: the Tiltfile is short (<200 lines, one resource per service), the Makefile targets remain unchanged, and the Tilt UI is largely intuitive.

**[R2] k3d resource overhead** → k3d uses one extra docker container compared to compose; the cluster itself adds a few hundred MB of memory. Mitigation: still well within laptop budgets; explicit `make clean` shuts it all down.

**[R3] Existing developers lose their compose Postgres data on first migration** → the named volume from compose isn't auto-imported into a k8s PVC. Mitigation: documented explicitly; `make seed` repopulates dev data quickly.

**[R4] gc-bridge's `node_modules` strategy changes** → compose used a named volume to avoid bind-mounting host `node_modules` into the container. In k8s, Tilt's sync wouldn't sync `node_modules` (gitignore'd), and the image build installs deps. Mitigation: image-layer caching handles steady-state; documented.

**[R5] Healthcheck mapping** → compose's healthchecks become k8s readiness/liveness probes. The mappings need to be set per-service. Mitigation: explicit per-service probe definitions in each YAML file.

**[R6] Workers don't hot-reload** → unchanged from today, but worth re-documenting in the new substrate (CLAUDE.md already calls this out for compose; we update it for Tilt).

**[R7] k3d UDP load balancer gotcha** → host port mappings must be declared at cluster-create time. If a future change needs a new UDP port, `make clean && make cluster` is required. Mitigation: pre-mapping 27015 for the inhouse-league change; documenting the gotcha.

**[R8] Premier path regression risk** → moving to a new orchestrator could subtly change env injection, service discovery, or healthcheck behavior in ways that break Premier ingest or parsing. Mitigation: the change is purely platform; we don't touch application code. End-to-end Premier-flow integration test acts as canary.

**[R9] Tilt secret regeneration races** → editing `.env` during `tilt up` triggers Secret regeneration + Pod restart; in-flight requests might fail briefly. Mitigation: dev-only concern; documented.

**[R10] Manifest drift between this repo and the prod-manifests repo** → since prod is in another repo, both can drift. Mitigation: out of scope for this change. Cross-repo CI / linting can be a follow-on if drift becomes painful.

## Migration Plan

1. **Land manifests + Tiltfile + Makefile rewrite in one PR.** Bundling avoids a half-migrated state where some developers are on compose and others on k8s.
2. **Delete `docker-compose.yml` outright.** No `legacy/` shim, no parallel-stack maintenance burden. If k3d/Tilt is broken on a developer's machine, the rollback path is `git revert <migration-commit>` — git already preserves the old compose stack in history without us double-maintaining it.
3. **Update CLAUDE.md** with the new dev workflow (k3d / Tilt / kubectl). Replace compose mentions with k8s equivalents. Keep the gotchas section but add k8s-specific ones (`make cluster` before `make up` on first run; UDP requires cluster-recreate; PVC lifecycle).
4. **Update root README** with prereqs (`k3d`, `kubectl`, `tilt`), install one-liners per OS, and the new boot sequence.
5. **No data migration.** Developers run `make clean` (which now deletes the cluster), `make cluster`, `make up`, and reseed from `make seed`.

## Open Questions

- **Tilt resource graph view** for the Tiltfile: do we group resources visually (data: postgres + seaweedfs; backend: migrate → api / workers; bridge: gc-bridge; ui: frontend)? Leaning yes; one-line per resource sets the label.
- **`make seed` and `make maps` first-run UX**: both depend on the api Pod being up. Tilt does that within ~30s of `make up`. Worth documenting "wait for `tilt up` to settle before running seed/maps" explicitly.
- **Cross-repo prod-manifest sync**: should we add a `make export-base-manifests` that produces a sanitized version of `dev/k8s/` for the prod-manifests repo to consume? Out of scope here; ask if it'd help once both repos are real.
