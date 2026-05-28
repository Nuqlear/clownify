# -*- mode: Python -*-
#
# clownify dev loop. Drives the local k3d cluster created by
# `scripts/cluster-up.sh`. Runs `tilt up` (via `make up`) to bring the
# stack online; `tilt down` (via `make down`) to stop everything but
# leave the cluster + PVCs intact.
#
# Layout: one resource per service. Images are built locally and pushed
# to the k3d-managed registry. .env at the repo root is rendered into a
# Kubernetes Secret on every run; manifests load it via envFrom.

# ---------------------------------------------------------------------------
# Safety guard: only let `tilt up` target the local k3d cluster. If the
# developer's kubectl context is pointing somewhere else (a shared dev
# cluster, prod, etc.) this errors before applying anything.
# ---------------------------------------------------------------------------
allow_k8s_contexts('k3d-clownify')

# ---------------------------------------------------------------------------
# Hard-fail if .env is missing. Without it, every Deployment that envFrom's
# `clownify-env` would crashloop with confusing errors. The README points
# at .env.example for the bootstrap copy.
# ---------------------------------------------------------------------------
if not os.path.exists('.env'):
    fail(
        '.env is missing at the repo root.\n' +
        'Copy .env.example to .env and fill in the required values:\n' +
        '    cp .env.example .env\n' +
        'See README.md for the list of values.'
    )

# ---------------------------------------------------------------------------
# Secret regeneration from .env. Tilt re-runs this whenever .env changes;
# Deployments that depend on `clownify-env-secret` restart automatically.
# ---------------------------------------------------------------------------
local_resource(
    'clownify-env-secret',
    cmd='kubectl create secret generic clownify-env --namespace clownify --from-env-file=.env --dry-run=client -o yaml | kubectl apply -f -',
    deps=['.env'],
    labels=['config'],
    auto_init=True,
    allow_parallel=True,
)

# ---------------------------------------------------------------------------
# Tilt extensions
# ---------------------------------------------------------------------------
# `restart_container()` is deprecated for k8s resources. `restart_process`
# wraps the container's entrypoint with a supervisor that re-execs the
# process on Tilt sync — same UX, supported approach.
load('ext://restart_process', 'docker_build_with_restart')

# ---------------------------------------------------------------------------
# Image builds. Three images:
#   - clownify-py (shared by api, migrate, ingest-worker, parser-worker)
#   - clownify-gc-bridge (the Node Steam GC sidecar)
#   - clownify-frontend (dev-server with vite HMR)
#
# live_update keeps the image-rebuild slow path off the hot loop. For the
# Python image we sync ./backend/app and let uvicorn --reload handle
# reload; pip install only re-runs when pyproject.toml changes.
# ---------------------------------------------------------------------------
docker_build(
    'clownify-py',
    context='./backend',
    live_update=[
        sync('./backend/app', '/app/app'),
        sync('./backend/alembic', '/app/alembic'),
        sync('./backend/alembic.ini', '/app/alembic.ini'),
        sync('./backend/pyproject.toml', '/app/pyproject.toml'),
        # Dep refresh: the project uses pyproject.toml (`pip install -e .[dev]`),
        # not a requirements.txt. Triggered only when the manifest changes.
        run('pip install -e ".[dev]"', trigger=['./backend/pyproject.toml']),
    ],
)

# gc-bridge has only one Deployment that uses this image, so the
# restart_process wrapper (which bakes an entrypoint into the image) is a
# clean fit. Node's `node-globaloffensive` and `steam-user` keep in-memory
# session state, so we can't hot-swap modules — full process re-exec.
docker_build_with_restart(
    'clownify-gc-bridge',
    context='./gc-bridge',
    entrypoint=['node', 'src/server.js'],
    live_update=[
        sync('./gc-bridge/src', '/app/src'),
    ],
)

docker_build(
    'clownify-frontend',
    context='./frontend',
    live_update=[
        sync('./frontend/src', '/app/src'),
        sync('./frontend/public', '/app/public'),
        sync('./frontend/index.html', '/app/index.html'),
        sync('./frontend/vite.config.js', '/app/vite.config.js'),
        # vite HMR picks the changes up in the browser; no restart needed.
    ],
)

# cs2-server image — heavy (joedwards32/cs2 + matchzy plugin stack at
# ~5GB compressed) and built lazily. The Deployment lives at replicas: 0
# until the api Pod scales it up at lobby-creation time, so the image
# isn't actually pulled until someone clicks "launch" in the admin UI.
# Pre-build via `make inhouse-image` (or `tilt build cs2-server`) to
# avoid a 5–10 minute first-lobby cold start.
docker_build(
    'clownify-cs2-server',
    context='./cs2-server',
    # No live_update — image is opaque (no source files to sync) and
    # plugin upgrades happen via the ARGs in the Dockerfile.
)

# ---------------------------------------------------------------------------
# Apply manifests. Tilt parses every YAML in dev/k8s/ and groups resources
# by the workload kind it discovers (Deployment, Job, Service, etc.).
# ---------------------------------------------------------------------------
k8s_yaml([
    'dev/k8s/namespace.yaml',
    'dev/k8s/postgres.yaml',
    'dev/k8s/seaweedfs.yaml',
    'dev/k8s/migrate.yaml',
    'dev/k8s/seed-skins.yaml',
    'dev/k8s/api.yaml',
    'dev/k8s/ingest-worker.yaml',
    'dev/k8s/parser-worker.yaml',
    'dev/k8s/inhouse-worker.yaml',
    'dev/k8s/gc-bridge.yaml',
    'dev/k8s/frontend.yaml',
    'dev/k8s/cs2-server.yaml',
])

# ---------------------------------------------------------------------------
# Resource declarations. Each maps a Deployment/Job into a Tilt resource:
# UI label, port-forward, dependency chain. Host ports match what the
# compose stack used so muscle-memory URLs (localhost:5173, etc.) keep
# working.
# ---------------------------------------------------------------------------
k8s_resource(
    'postgres',
    port_forwards=['5432:5432'],
    labels=['data'],
    resource_deps=['clownify-env-secret'],
)

k8s_resource(
    'seaweedfs',
    port_forwards=['8333:8333'],
    labels=['data'],
    resource_deps=['clownify-env-secret'],
)

k8s_resource(
    'migrate',
    labels=['backend'],
    resource_deps=['postgres', 'clownify-env-secret'],
    # Tilt waits for Job completion before downstream resource_deps start;
    # tilt trigger migrate re-runs the Job on demand (used by `make migrate`).
    trigger_mode=TRIGGER_MODE_AUTO,
)

k8s_resource(
    'api',
    port_forwards=['8000:8000'],
    labels=['backend'],
    resource_deps=['migrate', 'clownify-env-secret'],
)

# Seeds skin_catalog + gambling cases by fetching the live skin/price
# dataset and upserting (idempotent). Runs after migrate on every up; on a
# fresh DB it repopulates automatically. `make seed-skins` re-runs it.
k8s_resource(
    'seed-skins',
    labels=['backend'],
    resource_deps=['migrate', 'clownify-env-secret'],
    trigger_mode=TRIGGER_MODE_AUTO,
)

k8s_resource(
    'ingest-worker',
    labels=['backend'],
    resource_deps=['migrate', 'seaweedfs', 'clownify-env-secret'],
)

k8s_resource(
    'parser-worker',
    labels=['backend'],
    resource_deps=['migrate', 'seaweedfs', 'clownify-env-secret'],
)

# inhouse-worker drains the inhouse_lobbies launch queue (scale-up +
# RCON matchzy_loadmatch_url). Grouped under `inhouse` so it sits next
# to cs2-server in the Tilt UI.
k8s_resource(
    'inhouse-worker',
    labels=['inhouse'],
    resource_deps=['migrate', 'clownify-env-secret'],
)

k8s_resource(
    'gc-bridge',
    port_forwards=['9001:9001'],
    labels=['bridge'],
    resource_deps=['clownify-env-secret'],
)

k8s_resource(
    'frontend',
    port_forwards=['5173:5173'],
    labels=['ui'],
    resource_deps=['api'],
)

# cs2-server idles at replicas: 0 until the inhouse-worker scales it
# up on launch. Labels it `inhouse` so it groups separately in the
# Tilt UI from the always-on `backend` services. Manual trigger mode
# so Tilt never spontaneously builds it — only `make inhouse-image` or
# clicking the build button in the UI kicks the build.
k8s_resource(
    'cs2-server',
    labels=['inhouse'],
    trigger_mode=TRIGGER_MODE_MANUAL,
    auto_init=False,
)

# cs2-prewarm — manual button that scales cs2-server 0→1, waits for
# Ready (SteamCMD installs CS2 to the PVC on a cold cluster — up to
# tens of minutes), then scales back to 0. Leaves the PVC populated
# so a subsequent real launch boots in ~30-60s instead of paying the
# SteamCMD download tax. Pure infra: no DB writes, no api involvement.
local_resource(
    'cs2-prewarm',
    cmd='make inhouse-prewarm',
    labels=['inhouse'],
    trigger_mode=TRIGGER_MODE_MANUAL,
    auto_init=False,
)
