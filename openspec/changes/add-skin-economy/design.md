## Context

Clownify runs a self-hosted inhouse CS2 league for a friend group. Match
results already flow through `parser-worker`, which after parsing an inhouse
match calls `apply_inhouse_rating` (ELO) at `parser_worker.py:481–496`.
Per-match crown/clown awards are resolved from participant votes in
`app/inhouse/awards.py` + `app/services/match_votes.py`. The inhouse match
itself is played on an on-demand `cs2-server` Deployment running
MetaMod + **CounterStrikeSharp v1.0.368** + matchzy, configured at runtime
via a signed HTTP config URL pushed over RCON (`matchzy_loadmatch_url`).

We are adding a virtual skin economy on top of this: earn currency from
results, spend it gambling (cases + upgrades), and wear equipped skins in the
live inhouse match. No skin plugin exists today; there is no real-money
component. Decisions already locked with the user: **custom CSS plugin that
reads from our backend (no MySQL)**, **all six features in one change**,
**catalog seeded from real CS2 paint kits**, **all-time single balance**.

## Goals / Non-Goals

**Goals:**

- A per-player all-time virtual balance, credited idempotently on inhouse
  match win and on crown/clown award, with a full transaction ledger.
- A skin catalog seeded from real CS2 paint-kit data (defindex + paint kit +
  rarity/tier + render metadata) so skins both display authentically and
  carry the fields a server-side plugin needs.
- A player inventory of owned skin instances (with rolled wear + seed) and a
  per-weapon equipped loadout.
- Server-authoritative gambling: three named cases with weighted drop tables,
  and a priced probabilistic skin upgrade, both audit-logged.
- Equipped skins of a live lobby's roster applied in-game via a custom
  CounterStrikeSharp plugin fetching a signed loadout endpoint.
- A Skins page in the web UI covering balance, inventory, catalog, equip,
  case-open, and upgrade.

**Non-Goals:**

- Real money, payments, trading between players, or a marketplace.
- Skins in Premier / official matchmaking (impossible — Valve-controlled;
  skins render on the inhouse server only).
- Per-season balance or inventory resets (balance is all-time).
- Full cryptographic provably-fair gambling with client-supplied seeds (we log
  server-side RNG inputs for audit; client-seed provable fairness is a possible
  later enhancement).

## Decisions

### D1 — Ledger is source of truth; materialized balance for reads

Mirror the rating split: `balance_ledger` (append-only, signed `amount`, a
`reason`, and a reference to what caused it) is authoritative; `player_balance`
(steam_id PK, `balance`, `updated_at`) is a materialized running total updated
in the same transaction via `INSERT … ON CONFLICT DO UPDATE`. Balance can
always be rebuilt by summing the ledger.

*Alternative considered:* a bare `balance` column on `players` with no ledger.
Rejected — no audit trail, can't explain "where did my currency go," and no
idempotency anchor for re-parses.

### D2 — Idempotent earns keyed on the cause

Earn ledger rows carry a unique key so retries/re-parses never double-pay:

- Win/crown/clown: `UNIQUE (match_id, player_steam_id, reason)` where `reason ∈
  {win, crown, clown}` — same shape as `inhouse_rating_history`'s
  `UNIQUE(match_id, player_steam_id)`. The credit functions use
  `ON CONFLICT DO NOTHING` and only bump `player_balance` on actual insert.
- Spends/grants from gambling: keyed by the gambling event row id
  (`case_open.id` / `skin_upgrade_attempt.id`), so a retried HTTP call can't
  charge twice.

### D3 — Earn hook points

- **Win:** inside the existing post-parse inhouse branch
  (`parser_worker.py:481–496`), right after `apply_inhouse_rating`. The winning
  team is derived from `final_score_t/_ct` → team-identity scores (reuse
  `rating_service._team_identity_scores`) against the lobby roster. Both
  members of the higher-scoring team get the win credit; ties pay a draw
  amount (configurable, may be 0).
- **Crown / clown:** credited at **award settlement**, not on every vote.
  Awards resolve live and can flip as votes arrive, so crediting eagerly would
  pay a moving target. A settlement step freezes a match's awards once and
  credits idempotently by `(match_id, reason)`. See D4 for the trigger.

### D4 — Award settlement freeze

A match's crown/clown awards are credited exactly once, at settlement.
Settlement records a `settled_at` marker (new column/table keyed by
`match_id`) and the frozen `crown_steam_id` / `clown_steam_id`. Trigger
(default, configurable): settle when both award categories have met quorum
**and** a settle window (`INHOUSE_AWARD_SETTLE_WINDOW`, default 24h after the
match) has elapsed, evaluated lazily on the votes read/cast path and/or a
periodic worker tick. Before settlement, awards stay live and editable; after,
they are frozen and credited. Admins may force-settle. This keeps credit
deterministic without blocking late voters.

### D5 — Catalog seeded from a public CS2 paint-kit dataset

Seed `skin_catalog` from a public, regularly-updated dataset of CS2 items
(e.g. a ByMykel/CSGO-API-style JSON: weapon name + defindex, paint kit id,
display name, rarity, image URL). A `make seed`-style script ingests it into
`skin_catalog`; rarities map to our internal tier ladder. We store paint-kit
id + weapon defindex because that is exactly what the CSS plugin needs to
apply a skin. Wear and pattern seed are *not* catalog-level — they are rolled
per owned instance (D6).

*Alternative considered:* hand-curated custom skins. Rejected per user choice —
real paint kits give authentic case-opening feel and are what the plugin
renders anyway.

### D6 — Owned skins are instances; equip is per weapon

`player_skin` is one owned instance: `catalog_id`, rolled `wear` (float),
pattern `seed` (int), `stattrak` (bool), `acquired_via` (case/upgrade/grant),
`acquired_at`. Cases and upgrades roll wear+seed at grant time. The equipped
loadout is `player_loadout` with `UNIQUE (player_steam_id, weapon_defindex)`
pointing at a `player_skin` — at most one equipped skin per weapon. Knives,
gloves, and agents are modeled as weapon-defindex slots too (the plugin
supports them); whether they ship in the v1 catalog is an open question (D-OQ).

### D7 — Gambling is server-authoritative and audit-logged

Cases: `skin_case` (key ∈ {djet, envy, nuqlear}, name, price) +
`skin_case_item` (case_id, catalog_id, weight, tier). Opening a case: an atomic
debit (D8) → weighted random pick over `skin_case_item.weight` → roll
wear+seed → insert `player_skin` → log `case_open` (player, case_id, cost,
granted `player_skin_id`, RNG inputs, created_at). RNG inputs (server seed +
nonce, and the hash published beforehand) are stored for audit so a player can
later verify the draw wasn't tampered with.

Upgrade: pick an owned `player_skin` (the stake) + a target catalog item of
higher value; pay a price; success probability is derived from the
value ratio and a configured house edge (e.g. `p ≈ stake_value /
(target_value × multiplier)`, clamped). On success the stake is replaced by a
newly granted target instance; on failure the stake is consumed. Logged in
`skin_upgrade_attempt` with the same RNG-audit fields.

All odds/prices live in config/seed data, never hard-coded in handlers.

### D8 — No overspend: atomic conditional debit

Spending uses a single guarded statement —
`UPDATE player_balance SET balance = balance - :cost WHERE steam_id = :id AND
balance >= :cost RETURNING balance` (or `SELECT … FOR UPDATE` then check) —
inside the same transaction that writes the ledger row and grants the item. A
zero-row result ⇒ insufficient funds ⇒ 402/409, nothing granted. This makes
concurrent case opens safe without app-level locks.

### D9 — In-match loadout: custom CSS plugin ← signed HTTP endpoint

A new `clownify-skins` CounterStrikeSharp plugin is bundled into the
`cs2-server` image (download/copy in `Dockerfile`, extract + register in
`entrypoint.sh`, alongside matchzy/CSS/MetaMod). After lobby scale-up the api
Pod RCONs a cvar (e.g. `clownify_skins_url
"http://api.clownify.svc.cluster.local:8000/api/inhouse/lobbies/{id}/loadout?token=<hmac>"`)
— exactly the matchzy delivery pattern. The plugin GETs that URL (in-cluster),
caches the roster→loadout map, and applies skins on player spawn by SteamID.
The endpoint renders the rostered players' equipped loadouts live from the DB
at fetch time; players without an equipped skin fall back to default. The
token is signed with a dedicated `SKINS_LOADOUT_AUTH_SECRET` (separate key from
matchzy's, per the existing privilege-isolation convention).

*Alternative considered:* WeaponPaints + MySQL sidecar. Rejected per user
choice — keeps everything in Postgres and reuses the signed-token + RCON path
already proven for matchzy.

### D10 — Backend + frontend layout

Backend: a new package (e.g. `app/economy/` for pure balance/gambling/upgrade
maths + `app/services/` for orchestration), new ORM models (one file each),
new Pydantic schemas, and new API routers (balance, catalog, inventory, cases,
upgrades, loadout). Frontend: a new Skins route/page reusing the
`WeaponIcon`/`TagIcon` glyph components, the sortable-table convention, and the
shared filter components; balance shown on the topbar/profile.

## Risks / Trade-offs

- **CSS skin plugin protocol drift** (Valve/CSS API churn, like gc-bridge) →
  Isolate all skin-application logic in the one `clownify-skins` plugin behind a
  stable HTTP contract; document it as the "look here first" spot, mirroring
  the gc-bridge convention.
- **Skins invisible outside the inhouse server** → Expected and documented;
  this is a server-side cosmetic, never Premier. Surface this clearly in the UI.
- **Award credit paying a moving target** (votes flip the winner) → Settlement
  freeze (D4): credit once, after quorum + window, idempotent on
  `(match_id, reason)`.
- **Overspend / double-grant under concurrency or HTTP retries** → Atomic
  conditional debit (D8) + event-id-keyed idempotent grants (D2).
- **Paint-kit dataset accuracy/availability** → Treat as cosmetic metadata;
  pin a dataset snapshot in the seed script; re-seed is idempotent (upsert by
  weapon defindex + paint kit id). A wrong image URL is cosmetic, not
  correctness-breaking.
- **Gambling fairness disputes** → Server-authoritative RNG with stored
  seed/nonce + pre-published hash gives an audit trail short of full provably-
  fair.
- **Plugin not ready on first lobby (image not pre-built)** → The cs2-server
  image is already opt-in (`make inhouse-image`); bundling the plugin keeps the
  same pre-build expectation. Document it in the gotcha list.
- **Knife/glove/agent application is fiddlier than weapon skins in CSS** →
  Model the slots generically; gate knives/gloves/agents behind D-OQ so v1 can
  ship weapons-first if needed.

## Migration Plan

1. Additive Alembic migrations for all new tables (no changes to existing
   columns). Review autogen per the project gotcha (index/JSONB drops).
2. Seed script ingests the paint-kit dataset into `skin_catalog` and inserts
   the three cases + drop tables (idempotent upsert), runnable via a
   `make seed`-style target.
3. Backend ships earn hooks behind config-default-on payouts; if payouts are 0
   the economy is inert, allowing a dark launch.
4. Build the cs2-server image with the `clownify-skins` plugin
   (`make inhouse-image`); the loadout RCON push is added to the lobby launch
   path but no-ops harmlessly if the plugin/cvar is absent.
5. Frontend Skins page ships behind the same backend availability.

**Rollback:** Revert the commit and drop the new tables — no existing data is
mutated, ratings/awards/matches are untouched. Per project convention, rollback
is `git revert`, not a `legacy/` shim. The cs2-server image reverts to the
matchzy-only build; the skins cvar simply goes unread.

## Open Questions — resolved during implementation

- **D-OQ1 — Award settlement trigger.** RESOLVED: auto-settle when *both*
  award categories have reached quorum AND `INHOUSE_AWARD_SETTLE_WINDOW_SECONDS`
  (default 86400 / 24h) has elapsed since the match, driven by a periodic sweep
  on the inhouse-worker's idle tick (`sweep_due_award_settlements`). Admins can
  settle immediately via `POST /api/admin/matches/{id}/settle-awards`.
- **D-OQ2 — Starter grants.** RESOLVED: configurable `ECONOMY_STARTER_BALANCE`
  (default 1000), posted as a one-time `starter` ledger row on first wallet
  touch so `balance == SUM(ledger)` holds. No starter skins — players run
  vanilla until they win/open one.
- **D-OQ3 — v1 catalog breadth.** RESOLVED: weapons + knives + gloves — the
  full ByMykel/CSGO-API `skins.json` snapshot (2072 entries), with knives and
  gloves promoted to the top tier (7). Agents deferred (separate dataset, not
  in `skins.json`).
- **D-OQ4 — Upgrade formula + house edge.** RESOLVED:
  `p = clamp((stake_tier / target_tier) / house_edge, 0, max_probability)` with
  `SKINS_UPGRADE_HOUSE_EDGE=1.15`, `SKINS_UPGRADE_MAX_PROBABILITY=0.90`, a flat
  `SKINS_UPGRADE_FEE` (default 50), and the stake consumed on failure
  (`SKINS_UPGRADE_CONSUME_STAKE_ON_FAILURE=true`). Tier number is the value
  proxy; a per-skin valuation can replace it later without touching callers.
- **D-OQ5 — Provably-fair depth.** RESOLVED: server seed + nonce + published
  `seed_hash` stored per draw (`case_open`, `skin_upgrade_attempt`). Full
  client-seed provable fairness is a possible later enhancement.
