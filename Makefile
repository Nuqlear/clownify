K3D        := k3d
CLUSTER    := clownify
# Pin kubectl to the k3d-clownify context so every Make target is robust
# against the developer's active kubectl context being something else
# entirely (and against `make cluster` no longer switching it; see
# scripts/cluster-up.sh's --kubeconfig-switch-context=false).
KUBECTL    := HTTP_PROXY= kubectl --context=k3d-$(CLUSTER)
KCTX_NS    := -n clownify
TILT       := tilt
# Tilt has no --context flag; instead we point it at a per-cluster
# kubeconfig file written by `k3d kubeconfig write`, whose current-context
# is already k3d-clownify. The user's ~/.kube/config is never read for
# tilt invocations, so their active context stays untouched.
TILT_KUBECONFIG = KUBECONFIG="$$($(K3D) kubeconfig write $(CLUSTER))"

# Current Premier rotation. Update when Valve rotates maps. Frontend renders
# `<img src="/maps/<match.map>.png">`, so the filename must match `matches.map`.
PREMIER_MAPS := de_ancient de_anubis de_dust2 de_inferno de_mirage de_nuke de_overpass de_train de_vertigo

# api Pod selector for one-shot `kubectl exec`s. Resolved fresh each call so
# rolling restarts don't strand the Makefile against a deleted Pod.
API_POD = $$($(KUBECTL) get pod $(KCTX_NS) -l app.kubernetes.io/name=api -o jsonpath='{.items[0].metadata.name}')

.PHONY: help check clean cluster cluster-delete cluster-restart db down inhouse-bots inhouse-image inhouse-prewarm inhouse-rcon logs maps migrate migration prereqs seed seed-from-prod up

help:  ## Show this help
	@awk -F':.*## ' '/^[a-zA-Z_-]+:.*## / {printf "  \033[1;36m%-22s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST) | sort

check:  ## Lint + typecheck + tests (api ruff/mypy/pytest + gc-bridge node --test)
	$(KUBECTL) exec $(KCTX_NS) deploy/api -- sh -c 'ruff check app && mypy && pytest -v'
	$(KUBECTL) exec $(KCTX_NS) deploy/gc-bridge -- npm test

clean:  ## Stop the stack AND wipe the cluster (deletes PVCs + registry)
	@printf "This deletes the '$(CLUSTER)' k3d cluster and ALL data (postgres, seaweedfs PVCs).\n"
	@printf "Type 'yes' to confirm: "; \
	read CONFIRM && [ "$$CONFIRM" = "yes" ] || (echo "aborted"; exit 1)
	-$(TILT_KUBECONFIG) $(TILT) down --delete-namespaces
	-$(K3D) cluster delete $(CLUSTER)

cluster:  ## Create the local k3d cluster (idempotent)
	@scripts/cluster-up.sh

cluster-delete:  ## Delete the local k3d cluster (does not prompt; use `make clean` for confirmation)
	$(K3D) cluster delete $(CLUSTER)

cluster-restart:  ## Stop+start the cluster (fixes broken in-cluster DNS after a host reboot; PVCs survive)
	$(K3D) cluster stop $(CLUSTER) && $(K3D) cluster start $(CLUSTER)

db:  ## Open psql against the dev database
	$(KUBECTL) exec -it $(KCTX_NS) deploy/postgres -- psql -U clownify -d clownify

# Make has no positional args. Capture any words after `make inhouse-bots ...`
# from MAKECMDGOALS as INHOUSE_BOTS_ARGS, and stub each extra word as a no-op
# target so make doesn't bail with "No rule to make target `5'".
ifeq (inhouse-bots,$(firstword $(MAKECMDGOALS)))
INHOUSE_BOTS_ARGS := $(wordlist 2,$(words $(MAKECMDGOALS)),$(MAKECMDGOALS))
ifneq ($(INHOUSE_BOTS_ARGS),)
$(eval $(INHOUSE_BOTS_ARGS):;@:)
endif
endif

inhouse-bots:  ## Fill the running cs2-server with bots for solo warmup testing (defaults 5T + 4CT; override e.g. `make inhouse-bots 3 3`)
	@POD=$(API_POD); \
	$(KUBECTL) cp scripts/inhouse_bots.py clownify/$$POD:/tmp/inhouse_bots.py; \
	$(KUBECTL) exec $(KCTX_NS) $$POD -- env PYTHONPATH=/app python /tmp/inhouse_bots.py $(INHOUSE_BOTS_ARGS)

inhouse-image:  ## Pre-build the cs2-server image (joedwards32/cs2 + matchzy stack, ~5GB compressed)
	$(TILT_KUBECONFIG) $(TILT) trigger cs2-server

inhouse-rcon:  ## Send one RCON command to the live cs2-server: `make inhouse-rcon CMD="mp_maxrounds 2"`
ifndef CMD
	$(error usage: make inhouse-rcon CMD="<rcon command>")
endif
	@$(KUBECTL) exec $(KCTX_NS) deploy/api -- env PYTHONPATH=/app python -c \
	'from app.inhouse.rcon import RconClient; from app.settings import get_settings as g; s = g(); \
	out = RconClient(s.cs2_rcon_service_host, s.cs2_rcon_port, s.cs2_rcon_password).__enter__().exec("$(CMD)").strip(); \
	print(out or "(no output)")'

inhouse-prewarm:  ## Warm cs2-install-pvc: scale cs2-server 0->1, wait for Ready, scale back to 0
	@echo "inhouse-prewarm: scaling cs2-server to 1 (first run installs ~30 GB CS2 via SteamCMD; can take 10+ minutes)"
	$(KUBECTL) scale $(KCTX_NS) deploy/cs2-server --replicas=1
	@echo "inhouse-prewarm: waiting for Deployment Available (readinessProbe = RCON port open)"
	$(KUBECTL) wait $(KCTX_NS) --for=condition=available --timeout=30m deploy/cs2-server
	@echo "inhouse-prewarm: scaling back to 0 — PVC is now warm for the next real launch"
	$(KUBECTL) scale $(KCTX_NS) deploy/cs2-server --replicas=0

down:  ## Stop the stack (cluster + PVCs preserved)
	$(TILT_KUBECONFIG) $(TILT) down

logs:  ## Tail logs: `make logs` (all) or `make logs s=api` (one service)
ifdef s
	$(KUBECTL) logs -f $(KCTX_NS) deploy/$(s) --tail=200
else
	$(KUBECTL) logs -f $(KCTX_NS) -l app.kubernetes.io/part-of=clownify --tail=200 --max-log-requests=20
endif

maps:  ## Download official radar PNGs + map-data.json into frontend/public/maps/ (via awpy)
	@POD=$(API_POD); \
	$(KUBECTL) exec $(KCTX_NS) $$POD -- awpy get maps; \
	for m in $(PREMIER_MAPS); do \
	    $(KUBECTL) cp clownify/$$POD:/root/.awpy/maps/$$m.png frontend/public/maps/$$m.png; \
	done; \
	$(KUBECTL) cp clownify/$$POD:/root/.awpy/maps/map-data.json frontend/public/maps/map-data.json

migrate:  ## Re-run the migrate Job (alembic upgrade head)
	$(TILT_KUBECONFIG) $(TILT) trigger migrate

migration:  ## Autogenerate a new migration: make migration name=add_xyz
ifndef name
	$(error usage: make migration name=description_in_snake_case)
endif
	@POD=$(API_POD); \
	$(KUBECTL) exec $(KCTX_NS) $$POD -- alembic revision --autogenerate -m "$(name)"; \
	$(KUBECTL) cp clownify/$$POD:/app/alembic/versions backend/alembic/versions

prereqs:  ## Verify k3d / kubectl / tilt / docker / jq versions
	@scripts/check-dev-prereqs.sh

CFG ?= scripts/seed.local.toml
FLAGS ?=

seed:  ## Seed admin creds + friends from $(CFG) and wake ingest (FLAGS=--no-wake to skip wake)
	@POD=$(API_POD); \
	$(KUBECTL) cp scripts clownify/$$POD:/tmp/scripts; \
	$(KUBECTL) exec $(KCTX_NS) $$POD -- env PYTHONPATH=/app \
	    python /tmp/scripts/seed_dev.py /tmp/scripts/$(notdir $(CFG)) $(FLAGS)

seed-skins:  ## Re-sync the skin catalog from the live dataset (re-runs the seed-skins Job)
	$(TILT_KUBECONFIG) $(TILT) trigger seed-skins

seed-cases:  ## (Re)build the designed gambling cases — run once after the catalog is seeded
	$(KUBECTL) exec $(KCTX_NS) deploy/api -- python -m app.skins.seed --cases
seed-from-prod:  ## Seed dev with the latest prod INHOUSE matches + demos from S3 (scrubs creds+sessions). FLAGS=--yes / --no-demos.
	@scripts/seed-from-prod.sh $(FLAGS)

up:  ## Start the stack (creates cluster if absent, then `tilt up`)
	@scripts/cluster-up.sh
	$(TILT_KUBECONFIG) $(TILT) up
