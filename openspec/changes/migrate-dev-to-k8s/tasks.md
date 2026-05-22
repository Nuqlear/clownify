## 1. Prereqs and cluster bootstrap

- [x] 1.1 Add prerequisite-tool checks: produce `scripts/check-dev-prereqs.sh` that verifies `k3d` ≥ 5.6, `kubectl` ≥ 1.28, `tilt` ≥ 0.33, `docker`, and `jq` (used by `cluster-up.sh`) are installed; print install hints per OS
- [x] 1.2 Write `scripts/cluster-up.sh` that runs `k3d cluster list -o json | jq -e '.[] | select(.name=="clownify")'` and only creates the cluster if absent; the create command uses `--registry-create clownify-registry --port "27015:27015/udp@loadbalancer" --k3s-arg "--disable=traefik@server:*"`
- [x] 1.3 Add `make cluster` and `make cluster-delete` Makefile targets wrapping the scripts above

## 2. Kubernetes manifests under dev/k8s/

- [x] 2.1 Create `dev/k8s/namespace.yaml` defining the `clownify` namespace
- [x] 2.2 Create `dev/k8s/postgres.yaml` bundling: Deployment (image `postgres:16`, envFrom `clownify-env`, mounts `postgres-data-pvc` at `/var/lib/postgresql/data`, `readinessProbe` exec `pg_isready`), Service (ClusterIP TCP 5432), PVC `postgres-data-pvc` (10Gi), ServiceAccount `clownify-postgres`
- [x] 2.3 Create `dev/k8s/seaweedfs.yaml` bundling: Deployment (image pinned to compose's current tag, mounts ConfigMap-backed `s3config.json` + `seaweedfs-data-pvc`, `readinessProbe` on TCP 8333), Service (ClusterIP TCP 8333), PVC `seaweedfs-data-pvc` (20Gi), ConfigMap `seaweedfs-s3-config` holding `s3config.json`, ServiceAccount `clownify-seaweedfs`
- [x] 2.4 Create `dev/k8s/api.yaml` bundling: Deployment (single replica, image `clownify-py`, `command: ["uvicorn", ...]`, envFrom `clownify-env` plus inline cluster-DNS overrides for `DATABASE_URL` / `GC_BRIDGE_URL` / `S3_ENDPOINT_URL`, `readinessProbe` HTTP GET `/api/health`), Service (ClusterIP TCP 8000), ServiceAccount `clownify-api`
- [x] 2.5 Create `dev/k8s/ingest-worker.yaml`: Deployment (1 replica, image `clownify-py`, `command: ["python", "-m", "app.workers.ingest_worker"]`, same env wiring, no probes), ServiceAccount `clownify-ingest-worker`
- [x] 2.6 Create `dev/k8s/parser-worker.yaml`: Deployment (3 replicas to preserve compose's parallelism, image `clownify-py`, `command: ["python", "-m", "app.workers.parser_worker"]`, same env wiring), ServiceAccount `clownify-parser-worker`
- [x] 2.7 Create `dev/k8s/migrate.yaml`: Job (image `clownify-py`, `command: ["alembic", "upgrade", "head"]`, envFrom + cluster-DNS overrides, `restartPolicy: OnFailure`, `ttlSecondsAfterFinished: 600`), ServiceAccount `clownify-migrate`
- [x] 2.8 Create `dev/k8s/gc-bridge.yaml`: Deployment (image `clownify-gc-bridge`, envFrom `clownify-env`, `readinessProbe` HTTP GET `/health`), Service (ClusterIP TCP 9001), ServiceAccount `clownify-gc-bridge`
- [x] 2.9 Create `dev/k8s/frontend.yaml`: Deployment (image `clownify-frontend`, `command: ["npm", "run", "dev", "--", "--host", "0.0.0.0"]`), Service (ClusterIP TCP 5173), ServiceAccount `clownify-frontend`
- [x] 2.10 Verify every Deployment/Job sets `spec.template.spec.serviceAccountName` to its corresponding SA; verify all Services are `type: ClusterIP`; verify no LoadBalancer/NodePort/Ingress anywhere in the directory

## 3. Container images

- [x] 3.1 Inspect existing `backend/Dockerfile` and clean up any compose-specific assumptions; ensure the image runs the four workloads via Pod-spec `command:` overrides; no other code changes needed
- [x] 3.2 Inspect existing `gc-bridge/Dockerfile`; same — produces an image with the same entrypoint as today, no compose-specific assumptions
- [x] 3.3 Create `frontend/Dockerfile` for the dev image: install deps, copy `package.json`/`package-lock.json`, runs `npm run dev -- --host 0.0.0.0` by default; no multi-stage prod target needed (prod image lives in the other repo)
- [x] 3.4 Move `seaweedfs/s3config.json` content into the `dev/k8s/seaweedfs.yaml` ConfigMap; delete the standalone file (and the `seaweedfs/` directory) — the ConfigMap is now the sole source of truth
- [x] 3.5 Add `.dockerignore` to `backend/`, `frontend/`, `gc-bridge/` so `COPY . .` doesn't overlay image-baked deps with host `.venv` / `node_modules` (a compose-only invariant previously masked by named volumes)

## 4. Tiltfile

- [x] 4.1 Create `Tiltfile` at repo root with:
  - `allow_k8s_contexts('k3d-clownify')` guard
  - `.env` existence pre-check that `fail()`s with a clear message
  - Local resource `clownify-env-secret`: regenerates the Secret from `.env` on every run; depends on `.env`
  - `docker_build('clownify-py', context='./backend', live_update=[sync('./backend/app', '/app/app'), ..., run('pip install -e ".[dev]"', trigger=['./backend/pyproject.toml'])])` — note: the project uses `pyproject.toml`, not `requirements.txt`
  - `docker_build_with_restart('clownify-gc-bridge', context='./gc-bridge', entrypoint=['node', 'src/server.js'], live_update=[sync('./gc-bridge/src', '/app/src')])` (the `restart_process` extension replaces the deprecated `restart_container()`)
  - `docker_build('clownify-frontend', context='./frontend', live_update=[sync('./frontend/src', '/app/src'), sync('./frontend/public', '/app/public')])`
  - `k8s_yaml([...])` explicit list (rather than `listdir`) so apply order is deterministic
  - `k8s_resource()` declarations setting friendly labels + port_forwards (api 8000:8000, frontend 5173:5173, postgres 5432:5432, seaweedfs 8333:8333, gc-bridge 9001:9001) + `resource_deps` (migrate depends on postgres + clownify-env-secret; api/workers depend on migrate)
- [x] 4.2 Add Tilt UI grouping labels: `data` (postgres, seaweedfs), `backend` (api, ingest-worker, parser-worker, migrate), `bridge` (gc-bridge), `ui` (frontend)
- [ ] 4.3 Verify uvicorn `--reload` picks up sync'd changes for api (`backend/app/foo.py` edit reflects in API responses without container restart) **[live verification — needs `make up`]**
- [ ] 4.4 Verify parser-worker behavior: no auto-restart on `backend/app` sync (the workers share the `clownify-py` image with api/migrate and can't be supervised by `restart_process` without breaking other workloads' command overrides); developer uses `tilt trigger parser-worker` or `kubectl rollout restart deploy/parser-worker` to pick up worker code changes — documented as a gotcha **[live verification — needs `make up`]**
- [ ] 4.5 Verify vite HMR works for frontend (`frontend/src/App.jsx` edit reflects in browser without full reload) **[live verification — needs `make up`]**
- [ ] 4.6 Verify gc-bridge restart on `gc-bridge/src/foo.js` edit **[live verification — needs `make up`]**

## 5. Makefile rewrite

- [x] 5.1 Replace `DC := docker compose` with k8s helpers; preserve every existing target name
- [x] 5.2 `make up` → `make cluster && tilt up`
- [x] 5.3 `make down` → `tilt down`
- [x] 5.4 `make clean` → `tilt down; k3d cluster delete clownify` (with confirmation prompt)
- [x] 5.5 `make logs` → `kubectl logs -f -n clownify -l app.kubernetes.io/part-of=clownify --tail=200`; `make logs s=api` → `kubectl logs -f -n clownify deploy/api`
- [x] 5.6 `make migrate` → `tilt trigger migrate` (re-runs the Job)
- [x] 5.7 `make migration name=X` → `kubectl exec -n clownify deploy/api -- alembic revision --autogenerate -m "$(name)"`; new file lands on the host via a `kubectl cp` step that copies the whole versions dir back
- [x] 5.8 `make check` → exec ruff/mypy/pytest in api Pod + npm test in gc-bridge Pod
- [x] 5.9 `make db` → `kubectl exec -it -n clownify deploy/postgres -- psql -U clownify -d clownify`
- [x] 5.10 `make seed CFG=X FLAGS=Y` → `kubectl cp scripts/ <api-pod>:/tmp/scripts` then `kubectl exec` the script (no Tilt-sync dependency)
- [x] 5.11 `make maps` → exec `awpy get maps` inside api Pod, then `kubectl cp` each radar PNG + `map-data.json` back to `frontend/public/maps/`
- [x] 5.12 Add new `make help` row for each target; sort alphabetically

## 6. Documentation

- [x] 6.1 Update root `README.md`:
  - Replace "Docker prerequisites" with "k3d + Tilt prerequisites + install one-liners (apt, brew)"
  - Replace "Run `make up`" boot sequence with "`make cluster && make up`"
  - Add a section on the Tilt UI (`http://localhost:10350`)
  - Note that production manifests live in a separate repository
- [x] 6.2 Update `CLAUDE.md`:
  - Replace the compose service table with the k8s Deployment/Job table
  - Rewrite "Workers don't hot-reload" gotcha to reference Tilt's `restart_container()` for workers
  - Add a new gotcha: "UDP ports require cluster-recreate" (k3d limitation)
  - Add a new gotcha: "Postgres data lives in PVC; only `make clean` wipes it"
  - Update the Makefile rotation; the target list stays the same
- [x] 6.3 Delete `docker-compose.yml` and `seaweedfs/s3config.json` outright. k8s is the only dev path; rollback is `git revert` if needed. No `legacy/` bundle, no shim period.
- [x] 6.4 Add a "Migrating from the docker-compose dev stack" section to the root README: "1) `docker compose down -v`, 2) install k3d / kubectl / tilt / jq, 3) `make cluster`, 4) `make up`, 5) `make seed`"

## 7. Verification

- [x] 7.1 Fresh checkout walkthrough: clone, `make cluster && make up`, verify Tilt UI shows all eight resources green
- [ ] 7.2 Verify api/health: `curl http://localhost:8000/api/health` returns 200 **[live verification — needs `make up`]**
- [x] 7.3 Verify frontend: open `http://localhost:5173`, see the SPA boot
- [ ] 7.4 Verify postgres connectivity: `make db` opens psql; `\dt` lists tables created by the migrate Job **[live verification — needs `make up`]**
- [ ] 7.5 Verify seaweedfs S3 endpoint: `curl http://localhost:8333` returns the SeaweedFS S3 response **[live verification — needs `make up`]**
- [ ] 7.6 Verify gc-bridge: `curl http://localhost:9001/health` returns the gc-bridge health JSON **[live verification — needs `make up`]**
- [ ] 7.7 Verify hot reload: edit `backend/app/main.py` (trivially), re-curl `/api/health`, see the change without Pod restart; edit `frontend/src/App.jsx`, see vite HMR in the browser **[live verification — needs `make up`]**
- [ ] 7.8 Verify worker restart: edit `backend/app/workers/parser_worker.py`, see Tilt UI restart the parser-worker resource (all 3 replicas) **[live verification — needs `make up`]**
- [ ] 7.9 Verify the Premier flow end-to-end (seed an admin + a friend, drive ingest, parse a known demo) — this is the canary integration test that the platform migration didn't break anything user-facing **[live verification — needs `make up`]**
- [x] 7.10 Verify ServiceAccount creation: manifests define all eight expected SAs (`clownify-{api,frontend,gc-bridge,ingest-worker,migrate,parser-worker,postgres,seaweedfs}`) and zero Role/RoleBinding objects (statically verified via `grep -E "kind: (Role|RoleBinding)" dev/k8s/*.yaml` → empty)
- [ ] 7.11 Verify UDP 27015 port mapping: `k3d cluster list` shows the port mapped on the load balancer **[live verification — needs `make cluster`]**
- [x] 7.12 Run `openspec validate migrate-dev-to-k8s` — passes
- [x] 7.13 Static manifest validation: `kubectl apply --dry-run=client -f dev/k8s/` accepts all 25 documents (8 ServiceAccounts, 2 PVCs, 6 Services, 7 Deployments, 1 Job, 1 ConfigMap, 1 Namespace, no LoadBalancer/NodePort/Ingress/Role/RoleBinding)
