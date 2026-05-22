// Team identity helpers — turn per-side round wins into per-team scores.
//
// CS2 Premier is MR12 first-to-13. Teams swap sides after round 12 and after
// every 3 OT rounds (OT itself is MR3 first-to-4). The "team" identity is the
// side a player STARTED on: team-T is the group with side_start="T", team-CT
// is the group with side_start="CT".
//
// The matches.final_score_t / _ct columns are per-side totals (T-side wins +
// CT-side wins, regardless of which team was on that side). To get the
// scoreboard "13-7"-style team identity score, we have to walk the rounds
// list and account for the side swap.

const HALFTIME_AFTER = 12; // rounds 1..12 are first half (Premier MR12)
const OT_HALF_LENGTH = 3;  // first OT half = rounds 25..27, second = 28..30, etc.

// True if at round R the team that started on T is currently on CT (sides
// have flipped at least once). The flip happens between R12 and R13 (halftime),
// then between R27 and R28 (after the first 3 OT rounds), then every 3 OT
// rounds. CS2 Premier OT: teams DO NOT swap at the start of OT — they
// continue on the side they ended regulation on. R is 1-indexed.
export function teamTIsOnCtAt(round) {
  if (round <= HALFTIME_AFTER) return false;             // first half: team-T on T
  if (round <= HALFTIME_AFTER * 2) return true;          // second half: team-T on CT
  const otRound = round - HALFTIME_AFTER * 2;            // 1, 2, 3, 4, …
  const otHalf = Math.ceil(otRound / OT_HALF_LENGTH);    // 1 = first OT half
  // OT half 1 (R25-27): team-T stays on CT (continues from end of regulation).
  // OT half 2 (R28-30): swap → team-T on T. And so on, alternating.
  return otHalf % 2 === 1;
}

// Round numbers at which the sides switch (Premier MR12). idx 0 of the
// returned array = the round AFTER halftime; subsequent entries = OT swaps.
export function sideSwitchRounds(rounds) {
  const maxRound = Math.max(0, ...rounds.map((r) => r.round_number));
  const out = [];
  if (maxRound > HALFTIME_AFTER) out.push(HALFTIME_AFTER + 1);
  let next = HALFTIME_AFTER * 2 + OT_HALF_LENGTH + 1; // first OT swap point
  while (next <= maxRound) {
    out.push(next);
    next += OT_HALF_LENGTH;
  }
  return out;
}

// Given match.rounds + match.players, return team-identity scores.
//   { teamT: { score, label, color }, teamCt: { score, label, color } }
// "teamT" = the squad whose players have side_start="T"; they wear orange.
export function computeTeamScores(rounds, players) {
  let teamT = 0;
  let teamCt = 0;
  for (const r of rounds ?? []) {
    if (!r.winner_side) continue;
    const flipped = teamTIsOnCtAt(r.round_number);
    // First half: team-T wears T, so winner_side=T → teamT +1.
    // Second half (flipped): team-T wears CT, so winner_side=CT → teamT +1.
    const teamTWon = flipped ? r.winner_side === "CT" : r.winner_side === "T";
    if (teamTWon) teamT += 1;
    else teamCt += 1;
  }

  const friendOnT = (players ?? []).some((p) => p.side_start === "T" && p.is_friend);
  const friendOnCt = (players ?? []).some((p) => p.side_start === "CT" && p.is_friend);

  return {
    teamT:  { score: teamT,  color: "var(--orange-400)", side: "T",  friendsHere: friendOnT },
    teamCt: { score: teamCt, color: "var(--info)",      side: "CT", friendsHere: friendOnCt && !friendOnT },
    // Best-effort halftime/OT swap rounds (R# of the FIRST round after each swap).
    swapRounds: sideSwitchRounds(rounds ?? []),
  };
}

// Was this round played by team T on the T side (vs on the CT side)?
// Used by the Rounds tab to know which start-side color to paint per round.
export function teamTSideAt(round) {
  return teamTIsOnCtAt(round) ? "CT" : "T";
}

// What side is a player on during round R? Pass their match-start side
// (player.side_start = "T"|"CT") and the round number. Returns "T" | "CT"
// or null if side_start is missing.
export function playerSideAt(sideStart, round) {
  if (sideStart !== "T" && sideStart !== "CT") return null;
  const flipped = teamTIsOnCtAt(round);
  if (sideStart === "T") return flipped ? "CT" : "T";
  return flipped ? "T" : "CT";
}
