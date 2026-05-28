## ADDED Requirements

### Requirement: Player virtual balance

The system SHALL maintain exactly one all-time virtual currency balance per
player, never reset by season. The balance SHALL never go negative. A
materialized balance total SHALL always equal the sum of that player's
balance ledger entries.

#### Scenario: New player has a defined starting balance

- **WHEN** a player exists in the system but has no balance ledger entries
- **THEN** the system reports their balance as the configured starting balance
  (default 0 unless a starter grant is configured)

#### Scenario: Balance equals the ledger sum

- **WHEN** a player has any combination of credit and debit ledger entries
- **THEN** their reported balance equals the signed sum of all those entries

#### Scenario: Balance cannot go negative

- **WHEN** any operation would reduce a player's balance below zero
- **THEN** the operation is rejected and the balance is unchanged

### Requirement: Earn on inhouse match win

The system SHALL credit each member of the winning team of a parsed inhouse
match with the configured win payout, exactly once per match.

#### Scenario: Winning team credited after parse

- **WHEN** an inhouse match finishes parsing and one team has the higher
  team-identity score
- **THEN** each player on that team receives one win credit of the configured
  amount and the losing team receives no win credit

#### Scenario: Re-parse does not double-pay

- **WHEN** the same inhouse match is parsed again
- **THEN** no additional win credit is recorded for any player (idempotent on
  `(match_id, player_steam_id, reason=win)`)

#### Scenario: Draw payout

- **WHEN** an inhouse match ends with equal team-identity scores
- **THEN** each player receives the configured draw payout (which MAY be zero)
  and no win credit

### Requirement: Earn on crown and clown awards

The system SHALL credit the crown awardee and the clown awardee of an inhouse
match with their configured payouts exactly once, at award settlement.

#### Scenario: Crown and clown credited at settlement

- **WHEN** a match's awards are settled with a resolved crown holder and clown
  holder
- **THEN** the crown holder receives the configured crown payout and the clown
  holder receives the configured clown payout, each as one ledger entry

#### Scenario: Pre-settlement vote changes do not pay

- **WHEN** votes change the live crown/clown holder before the match is settled
- **THEN** no crown or clown credit has been recorded yet

#### Scenario: Settlement is idempotent

- **WHEN** award settlement runs more than once for the same match
- **THEN** crown and clown credits are recorded at most once each (idempotent
  on `(match_id, reason)`)

#### Scenario: A category with no resolved winner pays nobody

- **WHEN** a match settles but a category (crown or clown) never reached quorum
- **THEN** no credit is recorded for that category

### Requirement: Balance ledger and audit

The system SHALL record every balance change as an append-only ledger entry
carrying the signed amount, a reason, and a reference to its cause, and SHALL
expose a player's balance and transaction history through the API.

#### Scenario: Every change is logged

- **WHEN** a player's balance changes for any reason (earn, case open, upgrade)
- **THEN** a ledger entry is appended recording the amount, reason, cause
  reference, and timestamp

#### Scenario: Player can read their balance and history

- **WHEN** a player requests their balance via the API
- **THEN** the response includes the current balance and a paginated list of
  ledger entries newest-first

### Requirement: Spending is atomic and guarded

The system SHALL debit a player's balance only when sufficient funds exist, in
a single atomic operation that records the ledger entry and the granted item in
the same transaction.

#### Scenario: Insufficient funds rejected

- **WHEN** a player attempts to spend more than their current balance
- **THEN** the spend is rejected with an insufficient-funds error and no ledger
  entry, debit, or item grant occurs

#### Scenario: Concurrent spends cannot overspend

- **WHEN** two spend operations for the same player race against a balance that
  can only cover one
- **THEN** exactly one succeeds and the other is rejected for insufficient funds
