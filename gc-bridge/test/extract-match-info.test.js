// Pure-function tests for extractMatchInfo. No network, no Steam, no app.
// Exercises the heuristics that map a raw node-globaloffensive Match into
// our { match_id, demo_url, played_at_unix, map, match_type } response.

import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { extractMatchInfo } from "../src/gc-client.js";

const tenPlayerReservation = { account_ids: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] };
const fourPlayerReservation = { account_ids: [1, 2, 3, 4, 0, 0, 0, 0, 0, 0] };

describe("extractMatchInfo", () => {
  test("premier match — b_switched_teams=true with 10 players", () => {
    const out = extractMatchInfo(
      {
        matchid: 12345,
        matchtime: 1700000000,
        roundstatsall: [
          { map: "de_anubis", b_switched_teams: true, reservation: tenPlayerReservation },
          { map: "https://example.com/match.dem.bz2" },
        ],
      },
      "CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE",
    );
    assert.equal(out.match_id, "12345");
    assert.equal(out.share_code, "CSGO-AAAAA-BBBBB-CCCCC-DDDDD-EEEEE");
    assert.equal(out.match_type, "premier");
    assert.equal(out.map, "de_anubis");
    assert.equal(out.demo_url, "https://example.com/match.dem.bz2");
    assert.equal(out.played_at_unix, 1700000000);
  });

  test("wingman match — ≤4 active reservation slots", () => {
    const out = extractMatchInfo(
      {
        matchid: 2,
        roundstatsall: [
          { map: "de_inferno", b_switched_teams: false, reservation: fourPlayerReservation },
          { map: "" },
        ],
      },
      "X",
    );
    assert.equal(out.match_type, "wingman");
  });

  test("competitive match — 10 players, no team switch", () => {
    const out = extractMatchInfo(
      {
        matchid: 3,
        roundstatsall: [
          { map: "de_mirage", b_switched_teams: false, reservation: tenPlayerReservation },
          {},
        ],
      },
      "X",
    );
    assert.equal(out.match_type, "competitive");
  });

  test("empty roundstatsall → unknown + nulls", () => {
    const out = extractMatchInfo({ matchid: 4, roundstatsall: [] }, "X");
    assert.equal(out.match_type, "unknown");
    assert.equal(out.demo_url, null);
    assert.equal(out.map, null);
  });

  test("missing roundstatsall entirely → unknown + nulls", () => {
    const out = extractMatchInfo({ matchid: 5 }, "X");
    assert.equal(out.match_type, "unknown");
    assert.equal(out.demo_url, null);
    assert.equal(out.map, null);
    assert.equal(out.played_at_unix, null);
  });

  test("non-URL value in last roundstats.map → demo_url null", () => {
    const out = extractMatchInfo(
      {
        matchid: 6,
        roundstatsall: [
          { map: "de_mirage", b_switched_teams: false, reservation: tenPlayerReservation },
          { map: "not-a-url" },
        ],
      },
      "X",
    );
    assert.equal(out.demo_url, null);
  });

  test("non-string map in firstRoundStats → map null", () => {
    const out = extractMatchInfo(
      {
        matchid: 7,
        roundstatsall: [
          { map: 42, b_switched_teams: false, reservation: tenPlayerReservation },
          {},
        ],
      },
      "X",
    );
    assert.equal(out.map, null);
    // Still classifiable as competitive — heuristic doesn't depend on map.
    assert.equal(out.match_type, "competitive");
  });

  test("matchid is stringified even when source is numeric", () => {
    const out = extractMatchInfo({ matchid: 999, roundstatsall: [] }, "X");
    assert.equal(typeof out.match_id, "string");
    assert.equal(out.match_id, "999");
  });
});
