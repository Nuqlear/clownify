## MODIFIED Requirements

### Requirement: Per-player per-match stats catalog

For every player in every parsed match, the service SHALL compute and persist the full 🟢 + 🟡 stats catalog. The catalog SHALL include: kills, deaths, assists, K/D ratio, ADR, headshot percentage, HLTV rating 2.1, KAST percent, damage dealt, damage taken, MVP rounds, multi-kill counts (2K/3K/4K/5K), wallbang kills, no-scope kills, knife kills, smoke kills, flashes thrown, smokes thrown, molotovs thrown, HE grenades thrown, flash duration delivered, enemies flashed, teammates flashed, self-flashes, HE damage, molotov damage, total utility damage, flash assists, smoke effectiveness percent, opening kills, opening deaths, opening duel win percent, trade kills, trade deaths, trade percent, clutches attempted and won for 1v1 through 1v5, equipment value spent, equipment value saved, money received from teammates, money dropped to teammates, saves, per-buy-state K/D for pistol/eco/anti-eco/force/full rounds, and the per-side counters: `t_rounds`, `ct_rounds`, `t_round_wins`, `ct_round_wins`, `t_kills`, `ct_kills`, `t_deaths`, `ct_deaths`, `t_damage_dealt`, `ct_damage_dealt`, `t_opening_kills`, `ct_opening_kills`, `t_opening_deaths`, `ct_opening_deaths`. The per-side counters SHALL attribute each round to the side the player was actually on for that round, accounting for the halftime side flip; the round count SHALL include only rounds in which the player was alive at round start.

#### Scenario: Stat row per player per match
- **WHEN** a match with 10 distinct players is parsed
- **THEN** `match_player_stats` contains exactly 10 rows for that match, one per SteamID, each populated with every field in the catalog

#### Scenario: Friend and non-friend stats both stored
- **WHEN** a parsed match has 3 registered friends and 7 non-friends
- **THEN** stats rows are written for all 10 players regardless of `is_friend` status

#### Scenario: Per-side counters honor halftime flip
- **WHEN** a player starts the match on T-side, plays all 24 rounds of a 13–11 match (12 rounds T-side, 12 rounds CT-side after the halftime flip), scores 8 of their kills as T and 7 as CT, and dies 5 times as T and 6 times as CT
- **THEN** the `match_player_stats` row records `t_rounds = 12`, `ct_rounds = 12`, `t_kills = 8`, `ct_kills = 7`, `t_deaths = 5`, `ct_deaths = 6`

#### Scenario: Per-side round wins
- **WHEN** the player's team wins 9 of the 12 T-side rounds and 4 of the 12 CT-side rounds
- **THEN** the row records `t_round_wins = 9` and `ct_round_wins = 4`

#### Scenario: Per-side counters null on legacy rows
- **WHEN** a match parsed before this change is read without being re-parsed
- **THEN** the per-side counter columns are SQL `NULL`, not `0`, so downstream aggregations can distinguish "no data" from "zero"

#### Scenario: Per-side opening duels attributed to the side at the time
- **WHEN** the player wins 2 opening duels as T (rounds 3 and 8) and loses 1 opening duel as CT (round 18)
- **THEN** the row records `t_opening_kills = 2`, `t_opening_deaths = 0`, `ct_opening_kills = 0`, `ct_opening_deaths = 1`
