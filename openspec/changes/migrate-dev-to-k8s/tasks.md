## 1. Prereqs and cluster bootstrap

- [ ] 1.1 Add prerequisite-tool checks: produce `scripts/check-dev-prereqs.sh` that verifies `k3d` ≥ 5.6, `kubectl` ≥ 1.28, `tilt` ≥ 0.33, `docker`, and `jq` (used by `cluster-up.sh`) are installed; print install hints per OS
- [ ] 1.2 Write `scripts/cluster-up.sh` that runs `k3d cluster list -o json | jq -e '.[] | select(.name=="clownify")'` and only creates the cluster if absent; the create command uses `--registry-create clownify-registry --port "27015:27015/udp@loadbalancer" --k3s-arg "--disable=traefik@server:*"`
- [ ] 1.3 Add `make cluster` and `make cluster-delete` Makefile targets wrapping the scripts above

## 2. Kubernetes manifests under dev/k8s/

- [ ] 2.1 Create `dev/k8s/namespace.yaml` defining the `clownify` namespace
- [ ] 2.2 Create `dev/k8s/postgres.yaml` bundling: Deployment (image `postgres:16`, envFrom `clownify-env`, mounts `postgres-data-pvc` at `/var/lib/postgresql/data`, `readinessProbe` exec `pg_isready`), Service (ClusterIP TCP 5432), PVC `postgres-data-pvc` (10Gi), ServiceAccount `clownify-postgres`
- [ ] 2.3 Create `dev/k8s/seaweedfs.yaml` bundling: Deployment (image pinned to compose's current tag, mounts ConfigMap-backed `s3config.json` + `seaweedfs-data-pvc`, `readinessProbe` on TCP 8333), Service (ClusterIP TCP 8333), PVC `seaweedfs-data-pvc` (20Gi), ConfigMap `seaweedfs-s3-config` holding `s3config.json`, ServiceAccount `clownify-seaweedfs`
- [ ] 2.4 Create `dev/k8s/api.yaml` bundling: Deployment (single replica, image `clownify-py`, `command: ["uvicorn", ...]`, envFrom `clownify-env` plus inline cluster-DNS overrides for `DATABASE_URL` / `GC_BRIDGE_URL` / `S3_ENDPOINT_URL`, `readinessProbe` HTTP GET `/api/health`), Service (ClusterIP TCP 8000), ServiceAccount `clownify-api`
- [ ] 2.5 Create `dev/k8s/ingest-worker.yaml`: Deployment (1 replica, image `clownify-py`, `command: ["python", "-m", "app.workers.ingest_worker"]`, same env wiring, no probes), ServiceAccount `clownify-ingest-worker`
- [ ] 2.6 Create `dev/k8s/parser-worker.yaml`: Deployment (3 replicas to preserve compose's parallelism, image `clownify-py`, `command: ["python", "-m", "app.workers.parser_worker"]`, same env wiring), ServiceAccount `clownify-parser-worker`
- [ ] 2.7 Create `dev/k8s/migrate.yaml`: Job (image `clownify-py`, `command: ["alembic", "upgrade", "head"]`, envFrom + cluster-DNS overrides, `restartPolicy: OnFailure`, `ttlSecondsAfterFinished: 600`), ServiceAccount `clownify-migrate`
- [ ] 2.8 Create `dev/k8s/gc-bridge.yaml`: Deployment (image `clownify-gc-bridge`, envFrom `clownify-env`, `readinessProbe` HTTP GET `/health`), Service (ClusterIP TCP 9001), ServiceAccount `clownify-gc-bridge`
- [ ] 2.9 Create `dev/k8s/frontend.yaml`: Deployment (image `clownify-frontend`, `command: ["npm", "run", "dev", "--", "--host", "0.0.0.0"]`), Service (ClusterIP TCP 5173), ServiceAccount `clownify-frontend`
- [ ] 2.10 Verify every Deployment/Job sets `spec.template.spec.serviceAccountName` to its corresponding SA; verify all Services are `type: ClusterIP`; verify no LoadBalancer/NodePort/Ingress anywhere in the directory

## 3. Container images

- [ ] 3.1 Inspect existing `backend/Dockerfile` and clean up any compose-specific assumptions; ensure the image runs the four workloads via Pod-spec `command:` overrides; no other code changes needed
- [ ] 3.2 Inspect existing `gc-bridge/Dockerfile`; same — produces an image with the same entrypoint as today, no compose-specific assumptions
- [ ] 3.3 Create `frontend/Dockerfile` for the dev image: install deps, copy `package.json`/`package-lock.json`, runs `npm run dev -- --host 0.0.0.0` by default; no multi-stage prod target needed (prod image lives in the other repo)
- [ ] 3.4 Move `seaweedfs/s3config.json` content into the `dev/k8s/seaweedfs.yaml` ConfigMap; delete or repurpose the standalone file with a comment pointing at the ConfigMap

## 4. Tiltfile

- [ ] 4.1 Create `Tiltfile` at repo root with:
  - `allow_k8s_contexts('k3d-clownify')` guard
  - Local resource `clownify-env-secret`: regenerates the Secret from `.env` on every run; depends on `.env`
  - `docker_build('clownify-py', context='./backend', live_update=[sync('./backend/app', '/app/app'), run('pip install -r requirements.txt', trigger=['./backend/requirements.txt'])])`
  - `docker_build('clownify-gc-bridge', context='./gc-bridge', live_update=[sync('./gc-bridge/src', '/app/src'), restart_container()])`
  - `docker_build('clownify-frontend', context='./frontend', live_update=[sync('./frontend/src', '/app/src'), sync('./frontend/public', '/app/public')])`
  - `k8s_yaml(listdir('dev/k8s'))` to apply every YAML in the manifest directory
  - `k8s_resource()` declarations setting friendly names + port_forwards (api 8000:8000, frontend 5173:5173, postgres 5432:5432, seaweedfs 8333:8333, gc-bridge 9001:9001) + `resource_deps` (migrate depends on postgres + clownify-env-secret; api/workers depend on migrate)
- [ ] 4.2 Add Tilt UI grouping labels: `data` (postgres, seaweedfs), `backend` (api, ingest-worker, parser-worker, migrate), `bridge` (gc-bridge), `ui` (frontend)
- [ ] 4.3 Verify uvicorn `--reload` picks up sync'd changes for api (`backend/app/foo.py` edit reflects in API responses without container restart)
- [ ] 4.4 Verify parser-worker triggers `restart_container()` on Python file change (3 replicas restart)
- [ ] 4.5 Verify vite HMR works for frontend (`frontend/src/App.jsx` edit reflects in browser without full reload)
- [ ] 4.6 Verify gc-bridge restart on `gc-bridge/src/foo.js` edit

## 5. Makefile rewrite

- [ ] 5.1 Replace `DC := docker compose` with k8s helpers; preserve every existing target name
- [ ] 5.2 `make up` → `make cluster && tilt up`
- [ ] 5.3 `make down` → `tilt down`
- [ ] 5.4 `make clean` → `tilt down; k3d cluster delete clownify` (with confirmation prompt)
- [ ] 5.5 `make logs` → `kubectl logs -f -n clownify -l app.kubernetes.io/part-of=clownify --tail=200`; `make logs s=api` → `kubectl logs -f -n clownify deploy/api`
- [ ] 5.6 `make migrate` → `tilt trigger migrate` (re-runs the Job)
- [ ] 5.7 `make migration name=X` → `kubectl exec -n clownify deploy/api -- alembic revision --autogenerate -m "$(name)"`; arrange for the new file to land on the host (Tilt bidirectional sync of `backend/alembic` or a `kubectl cp` step)
- [ ] 5.8 `make check` → exec ruff/mypy/pytest in api Pod + npm test in gc-bridge Pod
- [ ] 5.9 `make db` → `kubectl exec -it -n clownify deploy/postgres -- psql -U clownify -d clownify`
- [ ] 5.10 `make seed CFG=X FLAGS=Y` → kubectl exec inside api Pod with the script mounted (rely on Tilt sync of `scripts/`)
- [ ] 5.11 `make maps` → kubectl exec inside api Pod that writes radar PNGs to a path that's synced back to `frontend/public/maps/`
- [ ] 5.12 Add new `make help` row for each target; sort alphabetically

## 6. Documentation

- [ ] 6.1 Update root `README.md`:
  - Replace "Docker prerequisites" with "k3d + Tilt prerequisites + install one-liners (apt, brew, asdf)"
  - Replace "Run `make up`" boot sequence with "`make cluster && make up`"
  - Add a section on the Tilt UI (`http://localhost:10350`)
  - Note that production manifests live in a separate repository (the project's prod-manifests repo)
- [ ] 6.2 Update `CLAUDE.md`:
  - Replace the compose service table with the k8s Deployment/Job table
  - Replace "Workers don't hot-reload" gotcha to reference Tilt's `restart_container()` for workers
  - Add a new gotcha: "UDP ports require cluster-recreate" (k3d limitation)
  - Add a new gotcha: "Postgres data lives in PVC; only `make clean` wipes it"
  - Update the Makefile rotation; the target list stays the same
- [ ] 6.3 Move `docker-compose.yml` to `legacy/docker-compose.yml` and add `legacy/README.md` explaining "rollback recipe — `cp legacy/docker-compose.yml ./ && docker compose up` for one release cycle while the k8s migration settles"
- [ ] 6.4 Add a "Migration guide for existing developers" section to the root README: "1) `make clean` (deletes compose stack + volumes), 2) install k3d / kubectl / tilt, 3) `make cluster`, 4) `make up`, 5) `make seed`"

## 7. Verification

- [ ] 7.1 Fresh checkout walkthrough: clone, `make cluster && make up`, verify Tilt UI shows all eight resources green
- [ ] 7.2 Verify api/health: `curl http://localhost:8000/api/health` returns 200
- [ ] 7.3 Verify frontend: open `http://localhost:5173`, see the SPA boot
- [ ] 7.4 Verify postgres connectivity: `make db` opens psql; `\dt` lists tables created by the migrate Job
- [ ] 7.5 Verify seaweedfs S3 endpoint: `curl http://localhost:8333` returns the SeaweedFS S3 response
- [ ] 7.6 Verify gc-bridge: `curl http://localhost:9001/health` returns the gc-bridge health JSON
- [ ] 7.7 Verify hot reload: edit `backend/app/main.py` (trivially), re-curl `/api/health`, see the change without Pod restart; edit `frontend/src/App.jsx`, see vite HMR in the browser
- [ ] 7.8 Verify worker restart: edit `backend/app/workers/parser_worker.py`, see Tilt UI restart the parser-worker resource (all 3 replicas)
- [ ] 7.9 Verify the Premier flow end-to-end (seed an admin + a friend, drive ingest, parse a known demo) — this is the canary integration test that the platform migration didn't break anything user-facing
- [ ] 7.10 Verify ServiceAccount creation: `kubectl get sa -n clownify` lists all eight expected SAs and no RoleBindings exist
- [ ] 7.11 Verify UDP 27015 port mapping: `k3d cluster list` shows the port mapped on the load balancer
- [ ] 7.12 Run `openspec validate migrate-dev-to-k8s` and resolve any spec validation errors
