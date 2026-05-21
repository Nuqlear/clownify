## MODIFIED Requirements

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

The route `/players/:steam_id` SHALL be accessible only for SteamIDs where `is_friend = true`. It SHALL render: avatar, alias-or-name, Steam profile link, a time-window selector (open-ended `since`/`until` date range; the UI provides quick-pick buttons for All time, 30d, and 7d as well as a custom range picker), key stats (matches played, win percent, HLTV rating 2.1, ADR, K/D, KAST, HS%, clutches won, multi-kills), a rating trend chart, a per-map breakdown table, a recent matches list scoped to this player, a recent highlights list scoped to this player split into "Highlights" (positive) and "Lowlights" (lowlight) sections — with neutral rows folded into Highlights — and a synergy panel showing win rate when paired with each other registered friend.

#### Scenario: Time-window change
- **WHEN** the user picks a narrower date range (e.g. switches from "All time" to "Last 30 days")
- **THEN** all stat figures, charts, and breakdowns on the page recompute against that range without a full page reload

#### Scenario: Recent highlights split by polarity
- **WHEN** the player profile renders the recent highlights section for a friend with 8 positive, 4 lowlight, and 1 neutral highlight in the time window
- **THEN** the Highlights section lists the 8 positive plus the 1 neutral row (sorted by recency), and the Lowlights section lists the 4 lowlight rows

## ADDED Requirements

### Requirement: Highlight type label mapping

The frontend SHALL expose a single mapping from `highlight_candidates.type` strings to human-readable labels, used consistently across the feed card teasers, the Match Detail Highlights tab, the Player Profile recent highlights section, and any other surface that renders a highlight type. Adding a new highlight type to the backend catalog without extending this mapping SHALL fall back to a humanized version of the raw type string (e.g., `self_kill_grenade` → `Self Kill Grenade`) rather than rendering the raw identifier.

#### Scenario: Known type renders as friendly label
- **WHEN** the UI renders a highlight with `type = "self_kill_grenade"`
- **THEN** the label is the curated string from the mapping (e.g., "Self frag (grenade)")

#### Scenario: Unknown type falls back to humanized form
- **WHEN** the backend adds a new type `time_clutch_won` and the frontend mapping has not been updated
- **THEN** the UI renders "Time Clutch Won" instead of the raw string `time_clutch_won`
