// Pure-function tests for extractMatchInfo. No network, no Steam, no app.
// Exercises the heuristics that map a raw node-globaloffensive Match into
// our { match_id, demo_url, played_at_unix, map, match_type } response.

import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { extractMatchInfo } from "../src/gc-client.js";

const tenPlayerReservation = { account_ids: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] };
const fourPlayerReservation = { account_ids: [1, 2, 3, 4, 0, 0, 0, 0, 0, 0] };

describe("extractMatchInfo", () => {
  test("premier match — reservation.game_type=520 on last roundstats", () => {
    const out = extractMatchInfo(
      {
        matchid: 12345,
        matchtime: 1700000000,
        roundstatsall: [
          { map: "de_anubis", reservation: { account_ids: tenPlayerReservation.account_ids } },
          {
            map: "https://example.com/match.dem.bz2",
            reservation: { account_ids: tenPlayerReservation.account_ids, game_type: 520 },
          },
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

  test("wingman match — reservation.game_type bit 0x002", () => {
    const out = extractMatchInfo(
      {
        matchid: 2,
        roundstatsall: [
          { map: "de_inferno", reservation: { account_ids: fourPlayerReservation.account_ids } },
          { map: "", reservation: { account_ids: fourPlayerReservation.account_ids, game_type: 0x002 } },
        ],
      },
      "X",
    );
    assert.equal(out.match_type, "wingman");
  });

  test("competitive match — reservation.game_type=8", () => {
    const out = extractMatchInfo(
      {
        matchid: 3,
        roundstatsall: [
          { map: "de_mirage", reservation: { account_ids: tenPlayerReservation.account_ids } },
          { reservation: { account_ids: tenPlayerReservation.account_ids, game_type: 8 } },
        ],
      },
      "X",
    );
    assert.equal(out.match_type, "competitive");
  });

  test("fallback — no game_type, ≤4 players → wingman", () => {
    const out = extractMatchInfo(
      {
        matchid: 21,
        roundstatsall: [
          { map: "de_inferno", reservation: fourPlayerReservation },
          {},
        ],
      },
      "X",
    );
    assert.equal(out.match_type, "wingman");
  });

  test("fallback — no game_type, b_switched_teams=true → premier", () => {
    const out = extractMatchInfo(
      {
        matchid: 22,
        roundstatsall: [
          { map: "de_mirage", b_switched_teams: true, reservation: tenPlayerReservation },
          {},
        ],
      },
      "X",
    );
    assert.equal(out.match_type, "premier");
  });

  test("fallback — no game_type, no switch → competitive", () => {
    const out = extractMatchInfo(
      {
        matchid: 23,
        roundstatsall: [
          { map: "de_mirage", reservation: tenPlayerReservation },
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
