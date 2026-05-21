## Why

The current `/players/:steam_id` page surfaces only seven numbers (matches, win %, HLTV rating, ADR, K/D, KAST, HS%, clutches, multi-kills) plus a thin per-map table, a recent-matches list, and a recency-ordered highlights feed. The parser already extracts a much richer data set — opening duels, trade rates, every 1vN clutch bucket, all utility metrics, side-aware kill events, hit-group damage, per-weapon kills — but none of it reaches the profile page. For a self-coaching dashboard the gap is the entire point of the project.

## What Changes

- **Per-map breakdown** gains four columns: utility damage, enemies flashed, opening-duel wins/attempts, and T-side vs CT-side win %.
- **Personal bests** card (new) lists single-match records: most kills, most deaths, highest ADR, highest HLTV rating, most multi-kill rounds, longest kill (distance + weapon), most clutches won, highest util damage, most opening kills. Each row links to the match.
- **T vs CT split** strip (new) shows win %, rating, ADR, K/D, and opening kills broken out by side.
- **Entry / Trade / Clutch** block (new) consolidates opening kills / deaths / duel-win %, got-traded %, trade-converter %, the full 1vX clutch grid, and the biggest clutch achieved.
- **Top weapons** mini-table (new) lists the player's top 5 weapons by kills with HS % and average damage per hit, drawn from the `kills` + `damages` event tables.
- **Hit-group breakdown** (new) charts share of damage dealt by head / chest / stomach / legs / arms.
- **Top highlights replaces recent highlights**: the same card now sorts by `significance_score DESC` instead of `played_at DESC`. Same split for lowlights.
- **Highlight tally** (new) shows a count per highlight type (positives + lowlights), plus the polarity ratio.
- **Schema**: add per-side columns to `match_player_stats` (`t_rounds`, `ct_rounds`, `t_kills`, `t_deaths`, `t_damage_dealt`, `ct_kills`, `ct_deaths`, `ct_damage_dealt`, `t_opening_kills`, `t_opening_deaths`, `ct_opening_kills`, `ct_opening_deaths`) so the side-split aggregations are a simple SUM over the per-match table instead of recomputing from raw kills + half-flip logic on every request.

## Capabilities

### Modified Capabilities

- `web-ui`: the Player profile page requirement gains the new sections (per-map columns, personal bests, T/CT split, entry/trade/clutch block, top weapons, hit groups, top highlights, highlight tally). The recent-highlights split-by-polarity scenario is replaced by a top-highlights scenario.
- `match-analysis`: the `match_player_stats` schema gains per-side counters; the per-match stats computation populates them.

### New Capabilities

_None — this change extends two existing capabilities._

## Impact

- **Schema**: one Alembic migration adds 12 nullable integer columns to `match_player_stats`. Existing rows stay null until re-parsed; UI gracefully renders `—` for missing values, so the side-split card progressively fills as matches re-parse.
- **Re-parse**: the admin re-parse endpoint already exists; running it match-by-match repopulates the new columns. No bulk migration script required.
- **Frontend**: extends `PlayerProfile.jsx` with new cards in the existing two-column grid; no new routes; sortable header convention already documented in CLAUDE.md applies to all new tables.
- **API**: `/api/players/{steam_id}` response gains seven new top-level objects (`personal_bests`, `side_split`, `entry_trade_clutch`, `top_weapons`, `hit_groups`, `highlight_tally`, plus `top_highlights` replacing `recent_highlights`). `map_breakdown` rows gain four columns. Existing fields are unchanged.
- **No worker hot-reload**: parser-worker must be restarted after deploying the new per-side aggregation in `app/analysis/stats.py`.
- **Out of scope**: position heatmaps, spray-pattern / first-bullet accuracy, view-angle / pre-aim analysis, weapon-tier flick metrics, leaderboard changes. These need new parsing work and are deferred.
