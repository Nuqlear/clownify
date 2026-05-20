DC := docker compose
# Override on the command line to point at a different python (e.g. a venv):
#   make dev-api PYTHON=backend/.venv/bin/python
PYTHON ?= python

.PHONY: help \
        up down clean logs logs-api logs-ingest logs-parser logs-gc-bridge \
        migrate migration db test check \
        dev-setup dev-pg dev-migrate \
        dev-api dev-ingest-worker dev-parser-worker dev-frontend dev-gc-bridge \
        dev-check

help:  ## Show this help
	@awk -F':.*## ' '/^# ==/ {gsub(/^# == | ==$$/, ""); print "\n\033[1;33m" $$0 "\033[0m"; next} /^[a-zA-Z_-]+:.*## / {printf "  \033[1;36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# == Docker stack (everything runs in compose) ==

up:  ## Start the stack (postgres + api + workers + gc-bridge + frontend, detached)
	$(DC) up -d

down:  ## Stop the stack (preserves volumes)
	$(DC) down

clean:  ## Stop the stack AND wipe all data (postgres + demo archive volumes)
	$(DC) down -v

logs:  ## Tail logs from all services
	$(DC) logs -f

logs-api:  ## Tail api logs
	$(DC) logs -f api

logs-ingest:  ## Tail ingest-worker logs
	$(DC) logs -f ingest-worker

logs-parser:  ## Tail parser-worker logs
	$(DC) logs -f parser-worker

logs-gc-bridge:  ## Tail gc-bridge logs (Steam GC sidecar)
	$(DC) logs -f gc-bridge

migrate:  ## Apply pending Alembic migrations (one-shot via the migrate service)
	$(DC) run --rm migrate

migration:  ## Autogenerate a new migration: make migration name=add_xyz
ifndef name
	$(error usage: make migration name=description_in_snake_case)
endif
	$(DC) run --rm --no-deps api alembic revision --autogenerate -m "$(name)"

db:  ## Open psql against the dev database
	$(DC) exec postgres psql -U clownify -d clownify

test:  ## Run pytest in the api container (unit + integration)
	$(DC) exec api pytest -v

check:  ## Lint + typecheck + test in the api container (full quality gate)
	$(DC) exec api ruff check app
	$(DC) exec api mypy
	$(DC) exec api pytest -v

# == Host dev (postgres in docker, services on host with hot-reload) ==
# Requires `make dev-setup` once. Then `source backend/.venv/bin/activate`.

dev-setup:  ## One-time: backend venv + frontend npm + gc-bridge npm
	cd backend && python3.11 -m venv .venv && .venv/bin/pip install --upgrade pip && .venv/bin/pip install -e ".[dev]"
	cd frontend && npm install
	cd gc-bridge && npm install

dev-pg:  ## Start only postgres in docker (detached)
	$(DC) up -d postgres

dev-migrate:  ## Apply alembic migrations against the host-reachable postgres
	cd backend && $(PYTHON) -m alembic upgrade head

dev-api:  ## Run uvicorn (api) on the host with hot-reload
	cd backend && $(PYTHON) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-ingest-worker:  ## Run the ingest worker on the host
	cd backend && $(PYTHON) -m app.workers.ingest_worker

dev-parser-worker:  ## Run the parser worker on the host
	cd backend && $(PYTHON) -m app.workers.parser_worker

dev-frontend:  ## Run Vite dev server on the host (proxies /api + /static to localhost:8000)
	cd frontend && BACKEND_URL=http://localhost:8000 npm run dev

dev-gc-bridge:  ## Run the gc-bridge Node service on the host
	cd gc-bridge && PORT=9001 node src/server.js

dev-check:  ## Lint + typecheck + test on the host (full quality gate)
	cd backend && $(PYTHON) -m ruff check app
	cd backend && $(PYTHON) -m mypy
	cd backend && $(PYTHON) -m pytest -v
