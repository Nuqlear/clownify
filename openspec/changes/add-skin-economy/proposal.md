## Why

The inhouse league already rewards skill with ELO, crowns, and clowns, but
those are abstract numbers on a leaderboard. A virtual skin economy turns
match results into something players *spend and show off*: win a game or earn
a crown/clown, bank some currency, gamble it on cases or skin upgrades, and
walk into the next inhouse match wearing what you won. It deepens the
play-loop for a small friend group with no real-money component — pure
bragging rights, server-side only.

## What Changes

- **Currency balance per player.** Every player accrues an all-time virtual
  balance. The balance is credited automatically when a player wins an
  inhouse match and when they receive a crown or a clown (clowns pay out too
  — losing funny is still content). Credits are recorded in an idempotent
  ledger so re-parses never double-pay.
- **Skin catalog seeded from real CS2 paint kits.** A catalog of weapons ×
  paint kits with authentic names, rarities/tiers, and the
  defindex/paint-kit/wear/seed data a server-side skin plugin needs to render
  them.
- **Player inventory + equipped loadout.** Players own skins (from cases,
  upgrades, or starter grants) and choose which owned skin to equip per
  weapon. The equipped loadout is the source of truth for what loads in-match.
- **Gambling: cases and upgrades.** A new Skins page lets players spend
  balance to (a) open one of three named cases — **djet case**, **envy case**,
  **nuqlear case** — each with a server-authoritative weighted drop table, or
  (b) upgrade an owned skin toward a higher tier for a price, with a
  multiplier-vs-probability outcome. All RNG is resolved server-side and
  logged for auditability.
- **In-match skin loading.** Equipped skins of the rostered players are
  applied automatically when an inhouse lobby goes live, via a new custom
  CounterStrikeSharp plugin that fetches the roster's loadout from a
  signed backend endpoint at match load and applies it on spawn. Skins render
  on the inhouse server only (not Premier).
- **New Skins page in the web UI** for browsing the catalog, equipping skins,
  viewing balance/inventory, and gambling.

## Capabilities

### New Capabilities

- `skin-economy`: Per-player virtual currency — the balance, the idempotent
  earn ledger (win / crown / clown credit rules wired to the existing
  post-parse and award-resolution hooks), and the balance/transaction read
  API.
- `skin-catalog-inventory`: The skin catalog seeded from real CS2 paint kits
  (tiers, rarities, render metadata), per-player owned-skin inventory, and the
  equip/loadout model + API.
- `skin-gambling`: Case opening (three named cases with weighted drop tables)
  and skin upgrades (priced, probabilistic), both server-authoritative with
  audit logging, spending against `skin-economy` balance and granting into
  `skin-catalog-inventory`.
- `inhouse-skin-loadout`: Applying rostered players' equipped skins in the
  live inhouse match — the signed roster-loadout endpoint plus the custom
  CounterStrikeSharp skin plugin bundled into the cs2-server image and wired
  into the lobby launch lifecycle.

### Modified Capabilities

<!-- None. Earn hooks attach to existing parser-worker / award-resolution
     code, but they add new behavior in new modules rather than changing the
     spec-level requirements of match-analysis or auth-and-friends. -->

## Impact

- **DB / migrations:** new tables — balance per player (or balance column on
  `players`), balance transaction ledger, skin catalog, case + drop-table
  definitions, player skin inventory, equipped loadout, and gambling audit
  logs (case opens, upgrades). All additive; idempotent earn writes mirror
  `inhouse_rating_history` (UNIQUE `(match_id, player_steam_id, reason)` +
  `on_conflict`).
- **Backend:** new `app/economy/` (or similar) modules for balance, catalog,
  inventory, and gambling RNG; new API routers (balance, catalog, inventory,
  cases, upgrades, roster-loadout); earn hooks added at
  `parser_worker.py:481–496` (after `apply_inhouse_rating`) and the award
  resolution path in `app/services/match_votes.py` / `app/inhouse/awards.py`.
- **cs2-server image:** add a custom CounterStrikeSharp skin plugin (build
  step in `cs2-server/Dockerfile`, extraction/config in `entrypoint.sh`),
  reusing the matchzy signed-token + RCON delivery pattern. No MySQL — the
  plugin reads from the backend over HTTP.
- **Inhouse lobby launch:** the launch lifecycle (`app/inhouse/*`,
  `inhouse_worker.py`) gains a step to expose/refresh the roster loadout so it
  is ready when the plugin fetches it at match load.
- **Frontend:** new Skins route/page (catalog browse, equip, balance,
  inventory, case-open + upgrade flows), reusing weapon-glyph and shared-table
  conventions; balance surfaced on the profile/topbar.
- **Settings:** new env config for case prices/odds, upgrade pricing,
  earn payout amounts, and the loadout-endpoint signing secret.
- **No real-money / payments.** Purely virtual, single friend group,
  server-side cosmetics only.
