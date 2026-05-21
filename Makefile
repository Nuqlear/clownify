DC := docker compose

# Current Premier rotation. Update when Valve rotates maps. Frontend renders
# `<img src="/maps/<match.map>.png">`, so the filename must match `matches.map`.
PREMIER_MAPS := de_ancient de_anubis de_dust2 de_inferno de_mirage de_nuke de_overpass de_train de_vertigo

.PHONY: help up down clean logs migrate migration check db maps seed

help:  ## Show this help
	@awk -F':.*## ' '/^[a-zA-Z_-]+:.*## / {printf "  \033[1;36m%-22s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

up:  ## Start the stack (postgres + migrate + api + workers + gc-bridge + frontend)
	$(DC) up -d

down:  ## Stop the stack (volumes preserved)
	$(DC) down

clean:  ## Stop the stack AND wipe all data (postgres + demo archive volumes)
	$(DC) down -v

logs:  ## Tail logs: `make logs` (all) or `make logs s=api` (one service)
	$(DC) logs -f $(s)

migrate:  ## Apply pending Alembic migrations (one-shot via the migrate service)
	$(DC) run --rm migrate

migration:  ## Autogenerate a new migration: make migration name=add_xyz
ifndef name
	$(error usage: make migration name=description_in_snake_case)
endif
	$(DC) run --rm --no-deps api alembic revision --autogenerate -m "$(name)"

check:  ## Lint + typecheck + tests (api ruff/mypy/pytest + gc-bridge node --test)
	$(DC) exec api ruff check app
	$(DC) exec api mypy
	$(DC) exec api pytest -v
	$(DC) exec gc-bridge npm test

db:  ## Open psql against the dev database
	$(DC) exec postgres psql -U clownify -d clownify

CFG ?= scripts/seed.local.toml
FLAGS ?=

seed:  ## Seed admin creds + friends from $(CFG) and wake ingest (FLAGS=--no-wake to skip wake)
	$(DC) run --rm --no-deps \
	  -v "$(CURDIR)/scripts:/scripts" \
	  -e PYTHONPATH=/app \
	  api python /scripts/seed_dev.py /scripts/$(notdir $(CFG)) $(FLAGS)

maps:  ## Download official radar PNGs + map-data.json into frontend/public/maps/ (via awpy)
	$(DC) run --rm --no-deps \
	  -v "$(CURDIR)/frontend/public/maps:/out" \
	  api sh -c 'awpy get maps \
	    && for m in $(PREMIER_MAPS); do cp /root/.awpy/maps/$$m.png /out/; done \
	    && cp /root/.awpy/maps/map-data.json /out/ \
	    && chown $(shell id -u):$(shell id -g) /out/*.png /out/map-data.json'
