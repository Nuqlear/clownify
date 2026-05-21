# Tasks

Dependency-ordered. Tick boxes as you go; `openspec validate
expand-player-profile-stats --strict` should pass at every commit.

## 1. Schema: per-side counters on match_player_stats

- [x] 1.1 Generate empty migration: `docker compose run --rm --no-deps api alembic revision -m "match_player_stats_per_side_counters"`
- [x] 1.2 Add nullable Integer columns to `match_player_stats` in the new revision: `t_rounds`, `ct_rounds`, `t_round_wins`, `ct_round_wins`, `t_kills`, `ct_kills`, `t_deaths`, `ct_deaths`, `t_damage_dealt`, `ct_damage_dealt`, `t_opening_kills`, `ct_opening_kills`, `t_opening_deaths`, `ct_opening_deaths`. All `nullable=True`, no server defaults so legacy rows stay NULL.
- [x] 1.3 Add matching `Mapped[int | None]` declarations on `app/models/stats.py`.
- [x] 1.4 Hand-review the revision before applying — autogen does not generate this since we are writing the revision body directly. Confirm only `match_player_stats` is touched.
- [x] 1.5 Apply: `make migrate`. Verify with `\d match_player_stats` in `make db`.

## 2. Parser: populate per-side counters

- [x] 2.1 In `app/analysis/stats.py`, locate the per-round attribution loop that already produces `match_player_stats`. Extend it with per-player side bookkeeping derived from `match_player.side_start` plus the round-half-flip rule (halftime is after round 12 for MR12; the side flips on round 13).
- [x] 2.2 Accumulate `t_kills` / `ct_kills` by inspecting each `kill` event's tick against the player's side that round.
- [x] 2.3 Accumulate `t_deaths` / `ct_deaths`, `t_damage_dealt` / `ct_damage_dealt`, `t_opening_kills` / `t_opening_deaths` / `ct_opening_kills` / `ct_opening_deaths` using the same per-round side mapping.
- [x] 2.4 Accumulate `t_rounds` / `ct_rounds` (rounds the player was alive at round start) and `t_round_wins` / `ct_round_wins` (matched against `rounds.winner_side`).
- [x] 2.5 Restart parser-worker (`docker compose restart parser-worker`) and re-parse one fixture match in dev. Verify `t_kills + ct_kills = kills` (sanity check) and `t_rounds + ct_rounds <= 24` for an MR12 match.
- [x] 2.6 Extend `tests/test_stats.py` with a unit case that constructs a synthetic match crossing halftime and asserts each per-side counter.
- [x] 2.7 Extend `tests/integration/test_parser_real_demo.py` to assert non-null per-side counters on the canary fixture demo.

## 3. API: player profile payload extensions

- [x] 3.1 Add Pydantic schemas in `app/schemas/players.py`:
  - `PersonalBestRow` (label, value, value_display, match_id, played_at, map)
  - `PersonalBests` (rows: list[PersonalBestRow])
  - `SideStat` (matches, win_percent, rating_hltv, adr, kd_ratio, opening_kills, kills, deaths, rounds)
  - `SideSplit` (t: SideStat, ct: SideStat)
  - `EntryTradeClutch` (opening_kills, opening_deaths, opening_duel_win_percent, entry_to_round_win_percent, trade_converter_percent, got_traded_percent, clutch_grid: list[ClutchBucketRow])
  - `ClutchBucketRow` (bucket: "1v1".."1v5", won, attempted, win_percent)
  - `TopWeaponRow` (weapon, kills, hs_percent, avg_damage)
  - `HitGroupRow` (group: "head" | "chest" | "stomach" | "arms" | "legs", damage, percent)
  - `HighlightTallyRow` (type, label, polarity, count)
  - `HighlightTally` (positive: list[HighlightTallyRow], lowlight: list[HighlightTallyRow], polarity_ratio: float | None, positive_total: int, lowlight_total: int)
- [x] 3.2 Extend `MapBreakdownRow` with `util_damage_per_round`, `enemies_flashed_per_round`, `opening_duel_attempts`, `opening_duel_wins`, `t_win_percent`, `ct_win_percent` (all `float | int | None`).
- [x] 3.3 Rename `RecentHighlightRow` → `TopHighlightRow` (or keep the row schema; rename only the field on the response). The field on `PlayerProfile` becomes `top_highlights: list[TopHighlightRow]`. Remove `recent_highlights`.
- [x] 3.4 Add fields to `PlayerProfile`: `side_split: SideSplit | None`, `personal_bests: PersonalBests`, `entry_trade_clutch: EntryTradeClutch`, `top_weapons: list[TopWeaponRow]`, `hit_groups: list[HitGroupRow]`, `highlight_tally: HighlightTally`. Keep all existing fields except `recent_highlights`.
- [x] 3.5 In `app/api/players.py::player_profile`, extend the SQL to compute each new section:
  - `personal_bests`: 9 `ORDER BY <metric> DESC LIMIT 1` queries (or one CTE returning 9 rows); "longest kill" pulls from `kills` table joined to `matches` for window filter.
  - `side_split`: `SELECT SUM(t_kills), SUM(ct_kills), …` over the window, joined to `matches` for `played_at` filter.
  - `entry_trade_clutch`: SUM aggregates of existing columns, derive percentages; clutch grid is 5 rows from clutch_1vN_att/won columns.
  - `top_weapons`: aggregate `kills` by `weapon` for `killer_steam_id`, LEFT JOIN matched `damages` rows for avg damage; ORDER BY kill count DESC LIMIT 5.
  - `hit_groups`: aggregate `damages` by `hitgroup` for `attacker_steam_id`, fold left/right arm & left/right leg into `arms` / `legs`.
  - `highlight_tally`: GROUP BY `type` over `highlight_candidates` for the player in the window, split by polarity, join `highlight_type_registry` for label.
  - `top_highlights`: change the existing recent-highlights SELECT to `ORDER BY significance_score DESC, played_at DESC LIMIT 10`; split positive (+ neutral) and lowlight client-side or via two SELECTs.
- [x] 3.6 Extend the map-breakdown SELECT in `app/api/players.py` to compute the six new columns. T/CT win % per map use the new per-side counters; util damage per round is `SUM(util_damage_total) / SUM(t_rounds + ct_rounds)` etc.
- [x] 3.7 "Biggest clutch" personal best: first try `SELECT type, significance_score, match_id FROM highlight_candidates WHERE player_steam_id = ? AND type IN ('clutch_1v2_won', 'clutch_1v3_won', 'clutch_1v4_won', 'clutch_1v5_won') ORDER BY significance_score DESC LIMIT 1`. If no row, fall back to `MAX(bucket)` from the clutch counters.
- [x] 3.8 Update `tests/unit/test_players_api.py` (or create) with fixtures covering: full payload shape, T/CT split null when no per-side data, hit-group empty when no damage rows, personal best fallback for biggest clutch, top weapons with damage join.

## 4. Frontend: profile page cards

- [x] 4.1 In `frontend/src/api/queries.js`, update `usePlayerProfile` to consume the new response keys. No new endpoint.
- [x] 4.2 Add a `SideSplitStrip` component under the existing `AggregateStrip` in `pages/PlayerProfile.jsx`. Render as a single horizontal strip with two halves labelled `T-SIDE` and `CT-SIDE`, each with win %, rating, ADR, K/D, opening kills. Render em-dashes when null.
- [x] 4.3 Extend `MapBreakdownCard` with six new columns. Make all columns sortable per the project's table convention (see `MatchDetail/Kills` as reference).
- [x] 4.4 Add `PersonalBestsCard` that takes the `personal_bests.rows` array and renders one row per record, each linking to `/match/<match_id>`. Use the existing record display style (tabular-num font, mono labels).
- [x] 4.5 Add `HighlightTallyCard` with a two-column grid: positives left, lowlights right. Top line shows polarity ratio. Use existing polarity colour tokens.
- [x] 4.6 Add `EntryCard`, `TradeCard`, `ClutchGridCard` as three sub-cards in a single row. The clutch grid is a small table with rows 1v1..1v5.
- [x] 4.7 Add `TopWeaponsCard` with weapon icon (use existing `WeaponIcon` component per CLAUDE.md), kills, HS%, avg damage. Five rows.
- [x] 4.8 Add `HitGroupsCard` rendering as a stacked horizontal bar or 5-row table. Pick one and stay consistent.
- [x] 4.9 Replace the existing `RecentHighlightsCard` with `TopHighlightsCard` / `TopLowlightsCard`. Same row component, different source ordering. Drop the polarity-split-from-recent logic and use the API's already-split arrays.
- [x] 4.10 Assemble the final layout per design D11: T/CT split below aggregate strip; personal bests + tally as a two-column row; entry/trade/clutch as a three-column row; top weapons + hit groups as a two-column row; top highlights + top lowlights in the right column under synergy.

## 5. Validation and rollout

- [x] 5.1 Run `make check` — all of ruff, mypy, pytest, and gc-bridge tests must pass.
- [ ] 5.2 Smoke test in browser: open the profile page for a friend with a populated history, walk every new card, verify em-dashes show on legacy matches that lack per-side data, sort each new sortable column, click into a personal-best record and confirm the linked match opens.
- [ ] 5.3 Re-parse a handful of matches via `POST /api/admin/matches/{id}/parse` to populate per-side counters on real data. Confirm the profile page now shows non-null T/CT cells.
- [ ] 5.4 Update `openspec/specs/` via `openspec archive expand-player-profile-stats -y` once tasks are complete.
