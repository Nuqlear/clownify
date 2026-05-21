## MODIFIED Requirements

### Requirement: Player profile page

The route `/players/:steam_id` SHALL be accessible only for SteamIDs where `is_friend = true`. It SHALL render: avatar, alias-or-name, Steam profile link, a time-window selector (open-ended `since`/`until` date range; the UI provides quick-pick buttons for All time, 30d, and 7d as well as a custom range picker), and the following sections, each scoped to the selected time window:

- **Key stats strip** — matches played, win percent, HLTV rating 2.1, ADR, K/D, KAST, HS%, clutches won, multi-kills (unchanged).
- **T vs CT split strip** — win percent, HLTV rating, ADR, K/D, opening kills, broken out by side. Rows for which the parser has not yet populated per-side counters SHALL render as em-dashes rather than zeroes.
- **Rating trend chart** — line chart of `match_player_stats.rating_hltv` over matches in the window (unchanged).
- **Per-map breakdown table** — one row per map played in the window with the columns: map, matches played, win percent, HLTV rating, ADR, HS percent, KAST percent, utility damage per round, enemies flashed per round, opening duel wins / attempts, T-side win percent, CT-side win percent. The table SHALL be sortable by every column via header clicks per the project's table convention.
- **Personal bests card** — single-row records over the window, one row per metric, each linking to the source match: most kills in a match, most deaths in a match (any result), highest ADR, highest HLTV rating, most multi-kill rounds (3K+), longest kill (distance plus weapon), most clutches won in a single match, highest utility damage in a match, most opening kills in a match, biggest clutch (the player's clutch-type highlight with the highest `significance_score`, falling back to the highest 1vN bucket won when no clutch highlight exists).
- **Highlight tally card** — counts grouped by `highlight_candidates.type`, split into two columns: positives (including `neutral`) on the left, lowlights on the right. Each column SHALL sort by count descending. The card SHALL also display the polarity ratio (positive count over lowlight count) as a single line above the columns.
- **Entry, trade, clutch block** — three side-by-side sub-cards covering, respectively: (1) opening kills, opening deaths, opening duel win percent, and entry-to-round-win conversion percent; (2) trade-converter percent (`trade_kills / kills`) and got-traded percent (`trade_deaths / deaths`); (3) the full 1vN clutch grid (1v1 through 1v5, won/attempted plus combined win percent).
- **Top weapons mini-table** — the player's top five weapons by kills in the window with kills, headshot percent, and average damage per kill columns.
- **Hit-group breakdown card** — share of total damage dealt by hit group (head / chest / stomach / arms / legs), rendered as either a stacked bar or a five-row table with damage and percent.
- **Recent matches list** — scoped to this player (unchanged).
- **Synergy panel** — win rate when paired with each other registered friend (unchanged).
- **Top highlights card** — replaces the previous "recent highlights" card. SHALL list the player's highlights in the window sorted by `significance_score` descending, with `played_at` descending as a tiebreak. Polarity SHALL be split: positives (including neutrals) in a "Top highlights" card and lowlights in a "Top lowlights" card. Each card SHALL show at most five rows.

#### Scenario: Time-window change
- **WHEN** the user picks a narrower date range (e.g. switches from "All time" to "Last 30 days")
- **THEN** all stat figures, charts, breakdowns, and new cards on the page recompute against that range without a full page reload

#### Scenario: Top highlights ordering
- **WHEN** the player profile renders the top highlights card for a friend whose window contains an `ace` with `significance_score = 220` and a `clutch_defuse` with `significance_score = 150`
- **THEN** the ace is shown above the clutch defuse regardless of which is more recent

#### Scenario: Top highlights split by polarity
- **WHEN** the player profile renders the highlights area for a friend with 8 positive, 4 lowlight, and 1 neutral highlight in the window
- **THEN** the "Top highlights" card lists the 8 positives plus the 1 neutral row (sorted by significance descending), and the "Top lowlights" card lists the 4 lowlight rows (sorted by significance descending)

#### Scenario: Highlight tally counts
- **WHEN** the player has 3 `ace`, 1 `clutch_defuse`, and 2 `team_kill` highlights in the window
- **THEN** the positives column shows `ace × 3` and `clutch_defuse × 1`, the lowlights column shows `team_kill × 2`, and the polarity ratio line reads `4 ↑ / 2 ↓ (2.0)`

#### Scenario: T/CT split with no per-side data
- **WHEN** every match in the window pre-dates the per-side stats migration and has null `t_rounds` / `ct_rounds`
- **THEN** the T/CT split strip renders each cell as an em-dash rather than `0` or `NaN`

#### Scenario: Per-map breakdown sort
- **WHEN** the user clicks the "T win %" column header on the per-map breakdown table
- **THEN** rows re-sort by T-side win percent descending; a second click flips to ascending; the active column shows a `▲` / `▼` arrow next to the label

#### Scenario: Personal best row links to match
- **WHEN** the user clicks the "most kills in a match" row in the personal bests card
- **THEN** the app navigates to `/match/<match_id>` for the match in which that record was set

#### Scenario: Hit-group breakdown empty data
- **WHEN** the player has zero parsed damage rows in the window (e.g. only skipped or cancelled matches)
- **THEN** the hit-group card renders an empty state rather than a zero-divisor error
