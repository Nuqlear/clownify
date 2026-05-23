## ADDED Requirements

### Requirement: Global match-type filter

The web UI SHALL expose a global "match type" filter with three pill values: `all` (default), `premier`, `inhouse`. The filter SHALL be rendered as a pill row in the topbar visible on every authenticated and anonymous route except `/login`. The active value SHALL be reflected in the URL as a `?match_type=` query parameter and persisted to localStorage under `clownify.matchTypeFilter` so reloads and follow-up tab opens preserve the selection. Every list/aggregation endpoint that backs the feed, leaderboard, player profile, matches list, and highlights surfaces SHALL accept a `match_type` query parameter and SHALL filter by `matches.match_type` accordingly. `match_type=all` SHALL impose no `matches.match_type` filter. Values `premier` and `inhouse` map to single-value equality on the column; rows with `match_type IN ('competitive', 'wingman')` fall under `all` only and are not exposed as a top-level pill in this change.

#### Scenario: Default value
- **WHEN** an anonymous user opens the feed for the first time on a clean browser
- **THEN** the match-type pill row shows `all` selected, no `?match_type=` query parameter is present, and the feed contains items from both Premier and Inhouse matches

#### Scenario: Selecting Inhouse propagates to URL and storage
- **WHEN** the user clicks the `inhouse` pill on the feed
- **THEN** the URL becomes `/?match_type=inhouse`, localStorage `clownify.matchTypeFilter = "inhouse"`, and the feed re-renders with only inhouse-sourced items

#### Scenario: URL takes precedence over storage on direct nav
- **WHEN** the user opens `/leaderboard?match_type=premier` with localStorage `clownify.matchTypeFilter = "inhouse"`
- **THEN** the active pill is `premier`, the leaderboard is filtered to premier, and localStorage is updated to `premier`

#### Scenario: Source carries across navigation
- **WHEN** the user has `match_type=inhouse` active on the feed and clicks through to a player profile
- **THEN** the player profile loads with `match_type=inhouse` already applied and the corresponding sections (stats, per-map, personal-bests, top-weapons, hit-groups, highlights) reflect inhouse-only data

#### Scenario: Source applies to leaderboard, profile, matches list, highlights
- **WHEN** the user toggles between `all` / `premier` / `inhouse`
- **THEN** the feed, the leaderboard rankings + min-matches threshold, the player profile's stats / per-map / personal-bests / top-weapons / hit-groups / highlights cards, the matches list, and the highlights surfaces all recompute against the selected source

### Requirement: Polymorphic feed of typed items

The feed endpoint backing `/` SHALL return a heterogeneous list of items rather than a list of Premier match cards. Each item SHALL carry a `type` discriminator and a type-specific `payload`. The two initial types are `premier_match` and `inhouse_match`; the response envelope SHALL be forward-compatible with additional types (e.g., `ai_analysis`) added in later changes without breaking clients that already render the existing two. Items SHALL be ordered by descending event timestamp (`occurred_at`) across types. The frontend SHALL maintain a registry keyed by `type` mapping to a card component; unknown types SHALL render a generic "Unknown item" placeholder rather than crashing.

The endpoint response SHALL be:

```json
{
  "items": [
    { "id": "<unique-id>", "type": "<type-discriminator>", "occurred_at": "<ISO-8601>", "payload": { ... } }
  ],
  "next_cursor": "<opaque-cursor-or-null>"
}
```

#### Scenario: Mixed feed
- **WHEN** the database contains both Premier and Inhouse matches interleaved over time
- **THEN** the feed response orders items strictly by `occurred_at` descending regardless of `type`; consecutive items may differ in type

#### Scenario: Unknown type forward-compatibility
- **WHEN** a future backend version emits an item with `type = "ai_analysis"` and the frontend bundle predates that type
- **THEN** the feed renders the surrounding known items normally and the unknown item displays a generic "Unknown item" placeholder; the page does not error

#### Scenario: Source filter prunes by source
- **WHEN** the user selects `match_type=premier` and the database has both Premier and Inhouse matches
- **THEN** the feed response contains only `premier_match` items; inhouse and future non-match items SHALL be excluded unless the future item type opts into a different match-type semantic

### Requirement: Premier match feed card

For `type = "premier_match"`, the feed SHALL render the existing friend-perspective card: map name, outcome (win/loss/tie) for each registered friend in the match, final score, relative time, one row per friend in the match with their K/D, ADR, rating, and any inline highlight badge, plus up to two highlight teasers sorted by descending `significance_score` with a "+N more" indicator if more exist. Polarity-blind highlight ranking (positive / lowlight / neutral) SHALL apply as before. This is the established Premier card behavior preserved unchanged.

#### Scenario: Card content
- **WHEN** the feed renders a `premier_match` item with 3 friends and 5 highlight candidates
- **THEN** the card shows 3 friend stat rows and exactly 2 highlight teasers ordered by descending significance score with "+3 more"

#### Scenario: Match with one friend
- **WHEN** the feed renders a `premier_match` item where exactly one registered friend played
- **THEN** the card shows one friend stat row

### Requirement: Inhouse match feed card

For `type = "inhouse_match"`, the feed SHALL render a team-vs-team card distinct from the Premier card. The card SHALL show: map name, season name, synthesized positional team labels ("Team A" on the left, "Team B" on the right — no per-lobby team names are stored or displayed) with the final score as `<team_a_score> – <team_b_score>` (or "Cancelled" / "In progress" / "Awaiting parse" for non-complete states), the date and relative time, both team rosters with each player's K/D, ADR, rating, and any inline highlight badge (no "friends-only" filtering — both teams' players are all friends and all SHALL be displayed), and up to two highlight teasers ordered by descending `significance_score` with a "+N more" indicator. Neither team SHALL be designated as "your team" or "the friends' team" at the card level — both teams are equally first-class.

#### Scenario: Inhouse card layout
- **WHEN** the feed renders an `inhouse_match` item for a completed match
- **THEN** the card shows both 5-player rosters side by side under the team names, the final score, the map, the season name, and up to two highlight teasers

#### Scenario: In-progress inhouse match
- **WHEN** the feed renders an `inhouse_match` item whose status is `live`
- **THEN** the card shows "In progress" in place of the score and renders a "Open lobby" affordance linking to `/inhouse/lobbies/:id` (visible to admin and to selected players; hidden from anonymous viewers and non-selected friends)

#### Scenario: Cancelled inhouse match in feed
- **WHEN** the feed renders an `inhouse_match` item whose status is `cancelled`
- **THEN** the card shows "Cancelled" in place of the score, both rosters as drafted at launch, and no highlight teasers

### Requirement: Feed filtering by friend (AND semantics) applies across types

The feed SHALL provide a multi-select filter listing all registered friends. Selecting one or more friends SHALL show only items in which **every** selected friend participated. For `premier_match` and `inhouse_match` items, participation means the friend appears in `match_players` (Premier) or in either team's roster (Inhouse). Future item types that do not have a friend-roster concept SHALL be hidden when any friend filter is active.

#### Scenario: Filter to multiple friends — inhouse match included if all play
- **WHEN** the user selects friends "Adam" and "Vitaly" and an inhouse match has both on opposite teams
- **THEN** the feed includes the inhouse match (participation is on either team)

#### Scenario: Filter excludes future types without rosters
- **WHEN** the user activates any friend filter and the backend includes a future item type that has no roster concept
- **THEN** that item is omitted from the response so the friend filter remains coherent

### Requirement: Polymorphic feed pagination

The feed SHALL load the most recent 25 items initially across all in-scope types and SHALL support loading older pages via infinite scroll using the opaque `next_cursor` returned in each response. The default window SHALL be the last 30 days across all types; older items SHALL load on user request via a "Load older" affordance.

#### Scenario: Initial load with mixed items
- **WHEN** the user opens the feed and the last 30 days contain a mix of Premier and Inhouse matches
- **THEN** the system returns the 25 most recent items by `occurred_at` regardless of type

#### Scenario: Cursor-based pagination
- **WHEN** the user scrolls past the last item in the current page
- **THEN** the next page is fetched using the prior response's `next_cursor`; items continue to interleave by `occurred_at`

### Requirement: Inhouse rating card on the player profile

When the active match-type filter is `inhouse` or `all`, the player profile (`/players/:steam_id`) SHALL render an "Inhouse rating" card. The card SHALL include a season picker defaulting to the active season; the rest of the card's data SHALL reflect the selected season. Within the selected season the card SHALL show: the friend's current rating from `player_inhouse_rating`, their rank among friends by current rating in that season, their season games-played count, and a line chart of `rating_after` over time drawn from `inhouse_rating_history` (ordered by `played_at` ascending). The card SHALL be hidden when the active match-type is `premier`. Friends with no `player_inhouse_rating` row in the selected season SHALL render the card with current rating `1000`, rank `—`, games played `0`, and an empty chart.

#### Scenario: Card shows when match-type filter includes inhouse
- **WHEN** the user views a player profile with `match_type=inhouse` or `match_type=all`
- **THEN** the Inhouse rating card is visible with a season picker (defaulting to active), current rating, rank, games played, and a rating-over-time line chart for the selected season

#### Scenario: Card hidden under premier-only
- **WHEN** the user toggles the match-type filter to `premier`
- **THEN** the Inhouse rating card disappears from the profile

#### Scenario: Switching seasons updates the card in place
- **WHEN** the user picks a closed prior season from the season picker
- **THEN** the rating, rank, games-played count, and chart re-render with that season's data; the rest of the profile is unchanged

#### Scenario: New friend with no inhouse matches in the active season
- **WHEN** the profile renders for a friend with no `player_inhouse_rating` row in the active season
- **THEN** the card shows `1000` as the current rating, `—` for rank, `0` games played, and an empty-state chart

### Requirement: Inhouse rating column on the leaderboard

When the active match-type filter is `inhouse` or `all`, the leaderboard (`/leaderboard`) SHALL expose a "Rating" column sortable like every other column per the project's table convention (click header to sort, click again to flip direction, `▲` / `▼` arrow on the active column). The column value SHALL be `player_inhouse_rating.rating` scoped to the active season (defaulting to 1000 when the row is missing). The leaderboard SHALL also expose a season picker (visible only when the match-type filter includes inhouse) defaulting to the active season; selecting a different season SHALL re-render the table using that season's `player_inhouse_rating` rows. When the active match-type is `premier`, the column and the season picker SHALL NOT be rendered.

#### Scenario: Rating column visible under inhouse or all
- **WHEN** the user views the leaderboard with `match_type=inhouse` or `match_type=all`
- **THEN** the table includes a "Rating" column scoped to the active season, populated from `player_inhouse_rating` and sortable via header clicks

#### Scenario: Rating column hidden under premier
- **WHEN** the user toggles the match-type filter to `premier`
- **THEN** the "Rating" column and the season picker are removed from the leaderboard table

#### Scenario: Default rank metric when match-type is inhouse
- **WHEN** the user lands on `/leaderboard?match_type=inhouse`
- **THEN** the default rank metric is the inhouse Rating column (descending), not HLTV Rating 2.1, and the min-matches threshold uses inhouse games played within the selected season

#### Scenario: Past-season leaderboard
- **WHEN** the user picks a closed prior season from the season picker
- **THEN** the leaderboard re-renders using that season's `player_inhouse_rating` rows; the "Rating" column reflects the closed season's final ratings

### Requirement: Match detail header is source-aware

On `/match/:match_id`, the header SHALL branch on `matches.match_type`. For `match_type = "premier"`, the existing layout SHALL apply unchanged: friends are surfaced on the right side of the header, the team containing the most friends is rendered first, and the Premier rank badge is shown. For `match_type = "inhouse"`, the header SHALL render a team-vs-team layout: team A on the left, team B on the right, in the order recorded on the corresponding `inhouse_lobbies` row (no friend-based reordering), with both rosters surfaced equally; the season name and an "Inhouse" badge SHALL be shown in place of the Premier rank/share-code affordance. All six existing tabs (Highlights, Timeline, Map, Rounds, Kills, Nades) SHALL remain available and functional for both sources. The match detail page SHALL link to the originating lobby at `/inhouse/lobbies/{lobby_id}` for any viewer authorized to see that lobby (admin or one of the ten selected players).

#### Scenario: Premier match header unchanged
- **WHEN** the user opens `/match/:match_id` for a match with `match_type = "premier"`
- **THEN** the header renders friends-on-the-right with the friend-heavy team first, the Premier rank badge, and the share-code affordance — exactly as before

#### Scenario: Inhouse match header is team-vs-team
- **WHEN** the user opens `/match/:match_id` for a match with `match_type = "inhouse"`
- **THEN** the header renders team A on the left and team B on the right in `inhouse_lobbies` row order, both rosters at equal weight, the season name, and an "Inhouse" badge instead of the Premier rank or share-code affordance

#### Scenario: Tabs work for both sources
- **WHEN** the user opens any of the six tabs on either a Premier or an Inhouse match
- **THEN** the tab content renders normally regardless of source

### Requirement: Admin seasons management page

The admin route `/admin/inhouse/seasons` SHALL list all seasons (active + closed) ordered by `started_at` descending. The page SHALL allow the admin to: (a) start a new season by name (button disabled while a season is already active); (b) close the active season (button disabled when no season is active). Closing SHALL require a confirmation dialog explaining that ratings will reset for the next season. The page SHALL also link from each season row to a season-scoped read-only leaderboard view at `/leaderboard?match_type=inhouse&season_id=<id>`.

#### Scenario: Non-admin cannot reach the page
- **WHEN** a non-admin user requests `/admin/inhouse/seasons`
- **THEN** the system returns HTTP 403

#### Scenario: Start season disabled when one is active
- **WHEN** the page renders with an active season present
- **THEN** the "Start new season" affordance is disabled with a tooltip explaining the active season must be closed first

#### Scenario: Close season requires confirmation
- **WHEN** the admin clicks "Close season"
- **THEN** a confirmation dialog appears explaining that ratings reset for the next season; only on confirm does the backend close the season

### Requirement: Admin inhouse lobby creation page

The admin SHALL have a route at `/admin/inhouse/lobbies/new` accessible only to the admin role. The page SHALL provide: (1) a banner showing the active season's name (or an empty-state directing the admin to `/admin/inhouse/seasons` to start one if no season is active); (2) a player picker built on the existing `PlayerMultiSelect` component scoped to `is_friend = true` players with a hard-cap of ten selections; (3) a map picker listing the active competitive map pool; (4) a "Preview balance" button that calls the preview endpoint and renders the proposed Team A / Team B split with each player's current rating in the active season and the post-balance rating delta between the two teams; (5) a "Launch" button that posts the actual creation endpoint and navigates to `/inhouse/lobbies/:id` on success. The page SHALL refuse to enable "Preview" or "Launch" until exactly ten players and one map are selected, AND an active season exists.

#### Scenario: Non-admin cannot reach the page
- **WHEN** a non-admin user requests `/admin/inhouse/lobbies/new`
- **THEN** the system returns HTTP 403

#### Scenario: Empty-state with no active season
- **WHEN** the page renders and no season has `ended_at IS NULL`
- **THEN** the banner shows an empty-state with a link to `/admin/inhouse/seasons`; the Preview and Launch buttons are disabled regardless of player/map selection

#### Scenario: Buttons disabled until ten + one + season
- **WHEN** the admin has selected fewer than ten players or no map, or no active season exists
- **THEN** "Preview balance" and "Launch" are disabled

#### Scenario: Preview renders the balanced split
- **WHEN** the admin clicks "Preview balance" with ten players, a map selected, and an active season
- **THEN** the page calls the preview endpoint and renders both teams with per-player ratings (from the active season) and the absolute rating delta between teams; no Deployment scale-up occurs

#### Scenario: Launch navigates to the lobby
- **WHEN** the admin clicks "Launch" after a successful preview
- **THEN** the backend creates the lobby, scales the cs2-server Deployment to 1, and the page navigates to `/inhouse/lobbies/{id}` showing the connect string once the Pod becomes Ready

### Requirement: Inhouse lobby detail page

The route `/inhouse/lobbies/:id` SHALL be accessible to the admin role and to the ten selected players (any other signed-in friend SHALL receive a redacted view per the inhouse-league connect-info requirement). This route lives outside `/admin/` because non-admin players also see it. The page SHALL show the lobby status (`pending` / `live` / `complete` / `cancelled`), the season the lobby was created in, the map, both teams with each player's rating, the connect string (when status is `pending` or `live` and the viewer is selected or admin), an admin-only "Cancel" button visible only while status is `pending` or `live`, and — once status reaches `complete` and `inhouse_lobbies.match_id` is set — a link to `/match/{match_id}` for the parsed result. The page SHALL surface the underlying cs2-server Pod state (scaling / pending / running / terminating / absent) so viewers can see when the server is ready to receive players.

#### Scenario: Selected friend sees connect info and Pod state
- **WHEN** one of the ten selected players opens the lobby page during `pending` or `live`
- **THEN** the page renders both teams, the connect string (only once the Pod reports Ready), the cs2-server Pod state, and no Cancel button

#### Scenario: Admin sees Cancel button
- **WHEN** the admin opens the lobby page during `pending` or `live`
- **THEN** the page renders the same lobby view plus the Cancel button

#### Scenario: Page transitions to parsed-result link on completion
- **WHEN** matchzy posts the demo, the parser runs to completion, and `inhouse_lobbies.match_id` is set
- **THEN** the page shows status `complete`, the cs2-server Pod state as `absent` (replicas scaled to 0), and a link to `/match/{match_id}` for the parsed `matches` row referenced by `inhouse_lobbies.match_id`

#### Scenario: Cancelled lobby
- **WHEN** an admin clicks Cancel while the lobby is `pending` or `live`
- **THEN** the page updates to `cancelled`, the connect string is hidden, the cs2-server Deployment is scaled to 0, and no parsed-result link appears
