## ADDED Requirements

### Requirement: Skin catalog from real CS2 paint kits

The system SHALL maintain a catalog of skins seeded from real CS2 paint-kit
data. Each catalog entry SHALL carry the weapon defindex, paint-kit id, display
name, rarity, internal tier, and a render image reference — enough to both
display the skin and apply it on a server-side plugin.

#### Scenario: Catalog entry has plugin-ready fields

- **WHEN** a catalog entry is read
- **THEN** it includes weapon defindex, paint-kit id, display name, rarity, and
  tier

#### Scenario: Seeding is idempotent

- **WHEN** the catalog seed runs more than once against the same dataset
- **THEN** each `(weapon defindex, paint-kit id)` exists exactly once (upserted,
  not duplicated)

#### Scenario: Browse the catalog

- **WHEN** a player requests the catalog via the API
- **THEN** the response lists catalog entries with their tier and rarity and
  supports filtering by weapon and tier

### Requirement: Player skin inventory

The system SHALL track each owned skin as a distinct instance belonging to a
player, carrying its rolled wear value, pattern seed, StatTrak flag, how it was
acquired, and when.

#### Scenario: Granted skin becomes an inventory instance

- **WHEN** a player acquires a skin (via case, upgrade, or grant)
- **THEN** a new inventory instance is created for that player with a rolled
  wear, pattern seed, StatTrak flag, acquisition source, and timestamp

#### Scenario: Player reads their inventory

- **WHEN** a player requests their inventory via the API
- **THEN** the response lists their owned skin instances with catalog details,
  wear, seed, StatTrak, and which are currently equipped

### Requirement: Per-weapon equipped loadout

The system SHALL let a player equip at most one owned skin per weapon slot, and
SHALL treat the equipped loadout as the source of truth for what loads in a
match.

#### Scenario: Equip an owned skin

- **WHEN** a player equips one of their owned skin instances for its weapon
- **THEN** that instance becomes the equipped skin for that weapon, replacing
  any previously equipped skin for the same weapon

#### Scenario: Cannot equip an unowned skin

- **WHEN** a player attempts to equip a skin instance they do not own
- **THEN** the request is rejected and the loadout is unchanged

#### Scenario: At most one skin equipped per weapon

- **WHEN** a player's loadout is read
- **THEN** each weapon slot has at most one equipped skin (enforced by a unique
  constraint on `(player, weapon defindex)`)

#### Scenario: Unequipping falls back to default

- **WHEN** a player has no skin equipped for a weapon
- **THEN** the loadout reports the default (vanilla) skin for that weapon
