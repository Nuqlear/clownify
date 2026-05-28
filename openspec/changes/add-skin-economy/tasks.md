## 1. Data model & migrations

- [x] 1.1 Add ORM models (one file each in `app/models/`): `player_balance`
  (steam_id PK, balance, updated_at) and `balance_ledger` (id, player_steam_id,
  amount signed, reason, ref_type, ref_id, match_id nullable, created_at) with
  `UNIQUE (match_id, player_steam_id, reason)` for earns
- [x] 1.2 Add `skin_catalog` model (weapon_defindex, weapon_name, paint_kit_id,
  display_name, rarity, tier, image_url) with `UNIQUE (weapon_defindex,
  paint_kit_id)`
- [x] 1.3 Add `player_skin` model (id, player_steam_id, catalog_id, wear, seed,
  stattrak, acquired_via, acquired_at) and `player_loadout` model with
  `UNIQUE (player_steam_id, weapon_defindex)` referencing a `player_skin`
- [x] 1.4 Add gambling models: `skin_case` (key, name, price), `skin_case_item`
  (case_id, catalog_id, weight, tier), `case_open` and `skin_upgrade_attempt`
  audit tables (cost, granted/consumed instance refs, RNG seed+nonce, created_at)
- [x] 1.5 Add award-settlement marker (column or table keyed by match_id:
  settled_at, crown_steam_id, clown_steam_id)
- [x] 1.6 Autogenerate the Alembic migration in the api Pod, copy back to host,
  and hand-review it (index/JSONB drops per the project gotcha); run `make migrate`

## 2. Settings & config

- [x] 2.1 Add settings: win/draw/crown/clown payout amounts, starter balance,
  award settle window, upgrade house edge + stake-loss rule, case prices/odds
  source, and `SKINS_LOADOUT_AUTH_SECRET`
- [x] 2.2 Document the new env vars in `.env` example and README; default payouts
  enabled, secret optional (economy dark-launches inert at 0 payouts)

## 3. Economy core (`skin-economy`)

- [x] 3.1 Implement balance read + ledger-sum reconciliation and the atomic
  guarded debit (`UPDATE … WHERE balance >= cost RETURNING`) as reusable helpers
- [x] 3.2 Implement idempotent credit helper keyed on `(match_id,
  player_steam_id, reason)` (`ON CONFLICT DO NOTHING` + materialized-balance bump)
- [x] 3.3 Add `GET /api/players/{steam_id}/balance` (balance + paginated ledger)
  router and Pydantic schemas
- [x] 3.4 Unit tests: starting balance, ledger=sum invariant, no-negative, atomic
  debit under concurrency, insufficient-funds rejection

## 4. Earn hooks (`skin-economy`)

- [x] 4.1 Implement `credit_balance_for_inhouse_match` (derive winning team from
  team-identity scores via `rating_service._team_identity_scores`); call it in
  `parser_worker.py:481–496` right after `apply_inhouse_rating`
- [x] 4.2 Implement award settlement (quorum + settle window, lazy + admin
  force-settle) that freezes crown/clown and credits idempotently on
  `(match_id, reason)`; wire into the votes read/cast path in
  `app/services/match_votes.py`
- [x] 4.3 Unit tests: win/draw credit, re-parse no double-pay, settlement freeze,
  pre-settlement vote flip pays nobody, no-quorum category pays nobody
- [x] 4.4 Restart parser-worker via Tilt trigger after editing the rating/earn
  step (workers don't hot-reload)

## 5. Catalog & inventory (`skin-catalog-inventory`)

- [x] 5.1 Write the catalog seed script: ingest a pinned public CS2 paint-kit
  dataset into `skin_catalog` (idempotent upsert), map rarities → internal tiers;
  wire a `make seed`-style entry
- [x] 5.2 Implement skin-grant helper (create `player_skin` with rolled
  wear+seed) reused by cases, upgrades, and starter grants
- [x] 5.3 Implement equip/unequip logic (own-check + per-weapon unique replace)
  and default-fallback resolution
- [x] 5.4 Add routers + schemas: `GET /api/skins/catalog` (filter by weapon/tier),
  `GET /api/players/{steam_id}/inventory`, equip/unequip endpoints
- [x] 5.5 Unit tests: idempotent seed, grant creates instance, equip replaces,
  cannot equip unowned, default fallback

## 6. Gambling (`skin-gambling`)

- [x] 6.1 Seed the three cases (`djet`, `envy`, `nuqlear`) + weighted drop tables
  from config/seed data
- [x] 6.2 Implement server-side weighted draw + RNG-audit capture (server seed +
  nonce + published hash) as a pure, testable function
- [x] 6.3 Implement case-open service: atomic debit → draw → roll → grant → log,
  idempotent on the case-open event; `POST /api/skins/cases/{key}/open` + schemas
- [x] 6.4 Implement upgrade service: odds = clamp(stake/(target×edge)),
  debit fee → roll → grant-or-consume → log; `GET` odds + `POST` attempt
  endpoints + schemas
- [x] 6.5 Unit tests: drop-weight distribution, insufficient-funds rejection,
  retried open no double-charge, upgrade success/failure paths, odds clamping,
  cannot upgrade unowned/in-flight skin

## 7. In-match loadout (`inhouse-skin-loadout`)

- [x] 7.1 Implement signed loadout endpoint `GET /api/inhouse/lobbies/{id}/loadout`
  (HMAC with `SKINS_LOADOUT_AUTH_SECRET`, separate from matchzy secret) returning
  per-SteamID defindex+paint_kit+wear+seed+stattrak, live from DB, default-omit
- [x] 7.2 Write the `clownify-skins` CounterStrikeSharp plugin: read URL from a
  cvar, GET the loadout, cache roster map, apply skins on player spawn
- [x] 7.3 Bundle the plugin into `cs2-server/Dockerfile` + register in
  `entrypoint.sh` (alongside matchzy/CSS/MetaMod)
- [x] 7.4 Add the loadout-URL RCON push to the lobby launch path after scale-up
  (mirror `matchzy_loadmatch_url`); fail-soft if delivery/fetch fails
- [x] 7.5 Tests: endpoint auth (valid/invalid token), default-omit; plugin test
  for apply-on-spawn (Node/`node --test`-style harness or CSS test as available);
  build the image via `make inhouse-image`

## 8. Frontend (`web-ui`)

- [x] 8.1 Add the Skins route/page: balance header, inventory grid (reuse
  `WeaponIcon`), catalog browse with sortable headers + shared filters
- [x] 8.2 Equip/unequip UI on owned skins; surface "inhouse-server-only" note
- [x] 8.3 Case-open flow (pick case → confirm spend → reveal granted skin) and
  upgrade flow (pick stake + target → show odds → attempt → result)
- [x] 8.4 Surface balance on the topbar/profile; add API hooks for balance,
  catalog, inventory, cases, upgrades

## 9. Quality gate & docs

- [x] 9.1 `make check` green (ruff + mypy strict + pytest in api Pod + gc-bridge
  tests); add mypy overrides for any unstubbed libs rather than `# type: ignore`
- [x] 9.2 Resolve the design Open Questions (settlement trigger, starter grants,
  catalog breadth incl. knives/gloves, upgrade formula, provable-fairness depth)
  or record the chosen defaults
- [x] 9.3 Add a CLAUDE.md gotcha for the skin plugin (the "look here first" spot,
  like gc-bridge) and the loadout-secret/RCON delivery; `openspec validate
  add-skin-economy`
