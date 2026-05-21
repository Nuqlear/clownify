# Design

## Context

The player profile page is the main "look at my game" surface for the
friend group. The parser already extracts the data the user wants
(utility, side-aware kills, hit groups, opening duels, every clutch
bucket); only the API + UI are behind. This change is mostly
plumbing — extend the response payload and add cards — with one
narrow exception: the T vs CT split is not derivable from
`match_player_stats` today because side changes at halftime and the
table is per-match, not per-round-per-side.

## D1. T/CT split: pre-compute columns vs query-time derivation

**Decision.** Add 12 nullable per-side counters to `match_player_stats`
(`t_rounds`, `ct_rounds`, `t_kills`, `t_deaths`, `t_damage_dealt`,
`ct_kills`, `ct_deaths`, `ct_damage_dealt`, `t_opening_kills`,
`t_opening_deaths`, `ct_opening_kills`, `ct_opening_deaths`) and
populate them during parse from the same per-round attribution loop
that already produces `match_player_stats`.

**Alternative considered.** Compute per side at query time by joining
`kills` and `damages` against `rounds` and applying side-flip logic
(player's `side_start` for rounds 1–12, opposite side for 13+ in
MR12 first-to-13). Rejected: every page load re-derives the same
numbers from ~10k event rows per match × ~50 matches in a typical
30-day window, and the SQL is non-trivial (player roster join +
side-flip CASE per round). Pre-computing is one parse pass per match
that turns a heavy query into a `SUM(t_kills)`.

**T-side win % vs CT-side win %.** Derived from `rounds.winner_side`
joined to the player's per-round side via the same flip logic — but
only once per match-player when persisting stats, then aggregated.
Specifically: `t_round_wins / t_rounds`. Compute and store
`t_round_wins` and `ct_round_wins` alongside the round counters.

(That's 14 new columns total, not 12 — counting fix.)

## D2. Top highlights vs recent highlights

**Decision.** Replace `recent_highlights` outright in both API and UI.
Sort by `significance_score DESC` with `played_at DESC` as tiebreak.
Keep the polarity split: positives (incl neutrals) and lowlights are
separate cards. The API field renames to `top_highlights`.

**Rationale.** The user explicitly chose this over keeping both. A
"recent" feed already exists on the match list and on every per-match
card; the profile page is for "what's my best stuff," so significance
order is the right default.

## D3. Personal bests: persisted view vs query-time MAX

**Decision.** Query-time. Each best is `SELECT … ORDER BY <metric>
DESC LIMIT 1` over `match_player_stats` joined to `matches` for the
window. With 50–500 matches per friend and an existing index on
`(steam_id, played_at)`, this is single-digit milliseconds.

**Alternative considered.** Materialise into a `player_records`
table. Rejected: stale-write risk after re-parse, more code for a
trivially-fast query.

**"Longest kill"** is the one personal-best that joins to events
rather than `match_player_stats`: `SELECT MAX(distance), weapon,
match_id FROM kills WHERE killer_steam_id = ?`. Add a covering index
on `kills(killer_steam_id, distance DESC)` if EXPLAIN shows a heap
scan; otherwise the existing `(match_id, round_number)` index is
fine because the query already filters by player.

## D4. Top weapons: kills-table aggregation

**Decision.** Aggregate `kills` rows by `weapon` for the player as
killer, returning the top 5 by count with derived HS % (`SUM(headshot)
/ COUNT(*)`) and avg damage per kill (`AVG(damage)` joined to
`damages` on `(match_id, round_number, victim_steam_id)` matched to
the same tick window). The damage join is the expensive part — single
match cardinality is fine, but a 30-day window can hit 100k+ damage
rows per player.

**Optimisation lever.** If the damage join shows up hot in profiling,
denormalise `avg_damage_per_kill` into `kills` at parse time
(`damage_to_victim_this_round`). Not in this change; flag in tasks.

## D5. Hit groups: damages-table aggregation

**Decision.** `SELECT hitgroup, SUM(damage), COUNT(*) FROM damages
WHERE attacker_steam_id = ? AND match_id IN (window)`. The existing
`(match_id, round_number)` index is fine; we filter further on
attacker. Group buckets: `head`, `chest`, `stomach`,
`left_arm`+`right_arm` → `arms`, `left_leg`+`right_leg` → `legs`.
Render as a stacked bar or 5-row table.

## D6. Map breakdown column additions

**Decision.** Extend `MapBreakdownRow` with `util_damage_per_round`
(avg of `util_damage_total / rounds_played`), `enemies_flashed_per_round`,
`opening_duel_attempts`, `opening_duel_wins`, `t_win_percent`,
`ct_win_percent`. Total 6 new columns (sortable per CLAUDE.md
convention — the existing MapBreakdownCard is the implementation
target).

**Visual cost.** 11 columns is a lot. Plan: keep map name + played
in the lefthand sticky group; the other columns scroll horizontally
on narrow viewports; or hide low-priority columns behind a "more
stats" toggle. Decide in implementation, not spec.

## D7. Highlight tally rendering

**Decision.** Grid of `{type, label, count, polarity}` derived from
`highlight_candidates` for the player in the window. Two columns:
positives on the left, lowlights on the right. Sort within each
column by count DESC. Show polarity ratio as a single line above
the grid: `<positive_count> ↑ / <lowlight_count> ↓ (ratio X.X)`.

The label comes from the existing `/api/highlight-types` registry
already consumed by the frontend; no new label mapping.

## D8. API payload growth

The profile response currently returns ~6 top-level objects. After
this change: 14 (`personal_bests`, `side_split`, `entry_trade_clutch`,
`top_weapons`, `hit_groups`, `top_highlights`, `highlight_tally` are
new; `map_breakdown` rows grow). Rough wire size estimate: +2–4 KB
per response (top weapons + tally dominate). React-query already
caches this, so the cost is one cold load per window change.

If wire size becomes a problem (it shouldn't at this user count),
the API can split into `/api/players/{id}/profile` and
`/api/players/{id}/stats/extended` and the UI lazy-loads the second
when the relevant cards scroll into view. Not in this change.

## D9. Open question: "biggest clutch"

How to score "biggest clutch"? Options:

1. Highest clutch bucket attempted and won (1v5 > 1v4 > … > 1v1).
2. Highest `significance_score` among the player's clutch-type
   highlights in the window.

**Decision.** Option 2. The highlight scoring layer (post
`rework-highlight-catalog`) already factors round timing, score
state, and economy into `significance_score`; reusing it keeps the
"biggest" definition consistent with the highlight feed. If no
clutch highlight exists in the window, the row falls back to
`MAX(bucket)` from `clutch_1vN_won` counters.

## D10. Re-parse cadence

The 14 new per-side columns are nullable. Old rows stay null;
profile API returns `null` and the UI renders `—`. Admin re-parses
matches one-by-one as desired. No bulk reprocessing job.

For local dev: a `make` target or one-shot script could iterate
`SELECT match_id FROM matches WHERE analysis_status = 'complete'
AND t_rounds IS NULL` and enqueue re-parses. Out of scope for the
spec; add as a tooling task if useful.

## D11. Frontend layout decision

The existing two-column grid (`3fr 2fr` for trend+map breakdown;
`2fr 1fr` for matches+synergy/highlights) is the slot we extend.
Proposed insertion order, top to bottom:

1. Hero + badges (existing)
2. Date range + record summary (existing)
3. Aggregate strip (existing)
4. **T/CT split strip** (new) — directly under aggregate strip, same visual treatment
5. Rating trend + Map breakdown (existing, extended)
6. **Personal bests + Highlight tally** (new, two-column)
7. **Entry/Trade/Clutch** block (new, three sub-cards in a row)
8. **Top weapons + Hit groups** (new, two-column)
9. Recent matches + (Synergy / **Top highlights** / **Top lowlights**) (existing column, highlights re-sorted)

Mockups belong in implementation, not spec.
