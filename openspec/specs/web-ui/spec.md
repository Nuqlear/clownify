# web-ui Specification

## Purpose
TBD - created by archiving change bootstrap-clownify. Update Purpose after archive.
## Requirements
### Requirement: Public read access, authenticated write actions

Read-only routes — `/` (feed), `/match/:id`, `/players`, `/players/:steam_id`, `/leaderboard` — SHALL be accessible to anonymous users without sign-in. Write/authenticated routes — `/onboarding`, `/me`, `/admin` — SHALL require an authenticated session backed by a SteamID on the allow-list (and the admin role for `/admin`). Unauthenticated requests to authenticated routes SHALL redirect to `/login`. `/login` SHALL display a single "Sign in with Steam" button and no other interactive elements. The project SHALL ship `robots.txt: Disallow: /` so the public surface is not indexed by default; admins may lift this manually.

#### Scenario: Anonymous user hits feed
- **WHEN** an anonymous user requests `/`
- **THEN** the system serves the feed page; the navigation shows a "Sign in" affordance instead of an avatar dropdown

#### Scenario: Anonymous user hits match detail
- **WHEN** an anonymous user requests `/match/:id`
- **THEN** the system serves the match detail page with all tabs available

#### Scenario: Anonymous user hits an authenticated route
- **WHEN** an anonymous user requests `/admin`, `/me`, or `/onboarding`
- **THEN** the system redirects to `/login`

#### Scenario: Authenticated user hits login
- **WHEN** a user with a valid session requests `/login`
- **THEN** the system redirects to `/` (feed)

#### Scenario: Default robots.txt
- **WHEN** any client requests `/robots.txt`
- **THEN** the response contains `User-agent: *` followed by `Disallow: /`

### Requirement: Feed page

The system SHALL render a feed at `/` listing matches in reverse-chronological order. Every match shown SHALL include at least one registered friend (i.e., every parsed match is eligible — non-friend-only matches do not exist because demos are only fetched per-friend). Each card SHALL display: map name, outcome (win/loss/tie), final score, relative time, one row per friend in the match (with their K/D, ADR, rating, and any inline highlight badge such as "ACE"), and up to two highlight teasers sorted by descending `significance_score` with a "+N more" indicator if more exist. Highlight teasers SHALL render with a visual treatment that reflects their `polarity`:

- `positive` — the existing accent-bar treatment;
- `lowlight` — a distinct treatment (e.g., red/clown accent) that clearly differentiates from positive;
- `neutral` — a third treatment distinct from both, used sparingly for events like `knife_fight` and `last_second_defuse`.

Lowlights and positive highlights SHALL be ranked together by `significance_score`; the top-2 cut is polarity-blind.

#### Scenario: Card content
- **WHEN** the feed renders a match with 3 friends and 5 highlight candidates
- **THEN** the card shows 3 friend stat rows and exactly 2 highlight teasers ordered by descending significance score with "+3 more"

#### Scenario: Lowlight teaser rendering
- **WHEN** a match's top-2 highlights are an `ace` (positive, score 150) and a `self_kill_grenade` (lowlight, score 79)
- **THEN** both render as teasers, the ace with the positive accent and the self-kill with the lowlight accent

#### Scenario: Match with one friend
- **WHEN** the feed renders a match where exactly one registered friend played
- **THEN** the card shows one friend stat row

### Requirement: Feed filtering by friend (AND semantics)

The feed SHALL provide a multi-select filter listing all registered friends. Selecting one or more friends SHALL show only matches in which **every** selected friend played (AND semantics). Clearing the selection SHALL restore the full feed.

#### Scenario: Filter to one friend
- **WHEN** the user selects only friend "Adam"
- **THEN** the feed shows only matches whose `match_players` includes Adam

#### Scenario: Filter to multiple friends — AND semantics
- **WHEN** the user selects friends "Adam" and "Vitaly"
- **THEN** the feed shows only matches that include BOTH Adam AND Vitaly; matches with only one of them are excluded

#### Scenario: Filter cleared
- **WHEN** the user clears all filter selections
- **THEN** the feed shows all matches

### Requirement: Feed pagination

The feed SHALL load the most recent 25 matches initially and SHALL support loading older pages via infinite scroll. The default window SHALL be the last 30 days; older matches SHALL load on user request via a "Load older" affordance.

#### Scenario: Initial load
- **WHEN** the user opens the feed
- **THEN** the system returns the 25 most recent matches from the last 30 days

#### Scenario: Scroll past last match in window
- **WHEN** the user scrolls past the last match in the current window
- **THEN** the system loads the next page of 25 matches

### Requirement: Match detail page with multi-tab layout

The route `/match/:match_id` SHALL render a header (map, score, date, friends in match) and six tabs: Highlights, Timeline, Map, Rounds, Kills, Nades. Each tab SHALL be lazy-loaded. The Highlights tab SHALL list all `highlight_candidates` for the match where the primary actor is a registered friend (positive and neutral) or where the friend is the victim for inverse lowlights (`got_knifed`, `got_ace_victim`). Rows SHALL be sortable by `type`, `player`, `round`, and `significance_score`. Rows SHALL be filterable by `polarity` (positive / lowlight / neutral) in addition to the existing player and round filters. Each row SHALL be visually marked by its polarity and SHALL retain the existing expand-to-replay interaction.

#### Scenario: Highlights tab default ordering
- **WHEN** the user opens the Highlights tab
- **THEN** the system lists all in-scope `highlight_candidates` sorted by descending `significance_score`, with each row marked by polarity

#### Scenario: Polarity filter
- **WHEN** the user filters to `polarity = "lowlight"` on the Highlights tab
- **THEN** only lowlight rows are shown; the existing player and round filters compose with the polarity filter

#### Scenario: Inverse-lowlight scoping
- **WHEN** the user opens the Highlights tab for a match where a registered friend was the victim of an opponent's `ace`
- **THEN** the tab shows a `got_ace_victim` row for that friend (polarity lowlight)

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

### Requirement: Leaderboard page

The route `/leaderboard` SHALL rank all `is_friend = true` players by a selectable metric. Available metrics SHALL include at minimum: HLTV Rating 2.1, K/D, ADR, KAST, HS%, win percent, utility damage per round, clutches won, multi-kill rounds, opening duel win percent, first-kill percent, survival percent. The page SHALL support a configurable minimum-matches threshold (default 5), an open-ended `since`/`until` date-range filter (UI offers All time / 30d / 7d quick-picks plus a custom range), and a per-map filter.

#### Scenario: Default leaderboard
- **WHEN** the user opens `/leaderboard`
- **THEN** the system ranks by HLTV Rating 2.1 over the last 30 days with min 5 matches, sorted descending

#### Scenario: Change rank metric
- **WHEN** the user selects "Utility damage per round"
- **THEN** the table re-sorts in place by that metric

#### Scenario: Min-matches filter applied
- **WHEN** the user sets min matches to 10 and a friend has played only 7 matches in the window
- **THEN** that friend is excluded from the table

### Requirement: Admin panel

The route `/admin` SHALL be accessible only to the admin role. It SHALL provide: a table of all registered players showing onboarded/active status and last match, an "Add Player" affordance accepting SteamID64 or profile URL, controls to set alias and unmark friends, a control to set the match-fetch polling interval, a status panel showing last poll time and next poll ETA, and a backfill control allowing the admin to select friends and a window (1–30 days) for one-shot backfill.

#### Scenario: Non-admin attempts admin route
- **WHEN** a non-admin user requests `/admin`
- **THEN** the system returns HTTP 403

#### Scenario: Admin backfill submission
- **WHEN** the admin selects two friends and "Last 14 days" then clicks "Backfill now"
- **THEN** the backend enqueues a backfill job for those two friends with a 14-day window and the UI shows live progress

### Requirement: Match deep links to local CS2 client

Every highlight candidate displayed in the UI SHALL include a button or link whose href is a `steam://rungameid/730//+playdemo "<demo-path>" +demo_goto <tick>` URI. Clicking the link SHALL be the user's local browser handing off to Steam; the server SHALL NOT attempt to launch CS2.

#### Scenario: Click a highlight deep link
- **WHEN** the user clicks "Open in CS2" on a highlight row
- **THEN** the browser opens the `steam://` URI and the system performs no further server-side action

### Requirement: Frontend stack and routing

The frontend SHALL be built with Vite, React, React Router, and `@tanstack/react-query`. Routes SHALL be: `/login`, `/` (feed), `/match/:match_id`, `/players`, `/players/:steam_id`, `/leaderboard`, `/admin`, `/me`. The build SHALL produce static assets servable by the FastAPI backend.

#### Scenario: Production build emits static assets
- **WHEN** `npm run build` runs from the frontend directory
- **THEN** the build produces a `dist/` directory containing an `index.html` and asset bundles that the backend can serve under `/`

### Requirement: clownify design system

The frontend SHALL adopt the clownify design-system visual language (dark-first terminal with warm-tinted neutral palette, single orange accent `#FF7A1A`, Geist Sans for prose and Geist Mono with tabular numerals for every quantitative value). All chrome — surfaces, rows, cards — SHALL be separated by 1 px hairline borders (`var(--border)`); box-shadows SHALL be reserved for overlay layers (menus, modals, tooltips). The frontend SHALL ship a single design-token stylesheet (`src/design-tokens.css`) holding semantic variables for color, type, spacing, radii, motion, and layout; raw hex colors and ad-hoc font stacks SHALL NOT appear in component source. Layout SHALL be a fixed 240 px left sidebar plus a sticky 56 px topbar; main content SHALL span the remaining viewport up to `var(--content-max)`. Stat labels (`adr`, `hs%`, `k/d`, etc.) and section eyebrows SHALL be lowercase mono; deltas SHALL always be signed (`+12`, `-3`).

#### Scenario: Design tokens stylesheet imported once at boot
- **WHEN** the SPA mounts
- **THEN** `src/design-tokens.css` is imported by `main.jsx` exactly once and exposes the full token set (`--bg`, `--surface-1..3`, `--fg-0..3`, `--accent`, `--positive/--negative/--warning/--info`, `--font-sans`, `--font-mono`, `--space-*`, `--radius-*`, `--dur-*`) to every component

#### Scenario: Shell layout
- **WHEN** any authenticated or anonymous route renders (except `/login`)
- **THEN** the layout is a fixed 240 px sidebar on the left with three primary nav items (feed, players, leaderboard) plus an admin entry-point in the topbar for admin users, a 56 px sticky topbar with breadcrumbs / search / refresh / user chip, and a main content column constrained to `var(--content-max)`

#### Scenario: Quantitative values use tabular monospace
- **WHEN** any number — KPI value, table cell, score, rating, delta, timestamp — is rendered
- **THEN** its font-family resolves to `var(--font-mono)` and `font-variant-numeric: tabular-nums` is applied so columns line up across rows

#### Scenario: Result chips are the only place semantic colors appear decoratively
- **WHEN** a match result (win/loss/draw), highlight badge, or signed delta renders
- **THEN** semantic colors (green/red/yellow/blue) are used; elsewhere the UI is monochrome built from the neutral palette and the single orange accent

#### Scenario: Login screen
- **WHEN** the user lands on `/login`
- **THEN** the screen is a centered single-column surface with the clownify logo mark, a "sign in with steam" Steam-blue button, an access-policy bullet list, and no sidebar / topbar chrome

### Requirement: Highlight type label mapping

The frontend SHALL expose a single mapping from `highlight_candidates.type` strings to human-readable labels, used consistently across the feed card teasers, the Match Detail Highlights tab, the Player Profile recent highlights section, and any other surface that renders a highlight type. Adding a new highlight type to the backend catalog without extending this mapping SHALL fall back to a humanized version of the raw type string (e.g., `self_kill_grenade` → `Self Kill Grenade`) rather than rendering the raw identifier.

#### Scenario: Known type renders as friendly label
- **WHEN** the UI renders a highlight with `type = "self_kill_grenade"`
- **THEN** the label is the curated string from the mapping (e.g., "Self frag (grenade)")

#### Scenario: Unknown type falls back to humanized form
- **WHEN** the backend adds a new type `time_clutch_won` and the frontend mapping has not been updated
- **THEN** the UI renders "Time Clutch Won" instead of the raw string `time_clutch_won`

