// gc-client.js
//
// Long-lived Steam + CS GC client. Login as the throwaway bot, launch
// CS2 game presence, then keep the GC connection warm so our HTTP
// handlers can fan out match-info requests with low latency.
//
// The match-resolution pattern mirrors cs-demo-downloader (claabs/cs-demo-downloader):
// keep a Map<matchId, resolve> while waiting for the GC's 'matchList' event.
// Multiple concurrent requestGame calls are safe — the event fires for each
// independently and we route via matchId.

import SteamUser from "steam-user";
import SteamTotp from "steam-totp";
import GlobalOffensive from "globaloffensive";
import csgoShareCode from "csgo-sharecode";

// csgo-sharecode is CommonJS; pull the named function off the default export.
// The library renamed `decodeMatchShareCode` to `decode` in 1.x and now
// returns matchId as a Long-style {low, high} pair instead of a BigInt, so
// we recombine into a stringifiable BigInt below.
const { decode: decodeShareCode } = csgoShareCode;

function shareCodeMatchId(shareCode) {
  const { matchId } = decodeShareCode(shareCode);
  return ((BigInt(matchId.high) << 32n) | BigInt(matchId.low >>> 0)).toString();
}

const CS2_APP_ID = 730;

export class GCClient {
  constructor({ username, password, sharedSecret, log }) {
    this.username = username;
    this.password = password;
    this.sharedSecret = sharedSecret;
    this.log = log.child({ component: "gc-client" });

    this.steamUser = new SteamUser();
    this.go = new GlobalOffensive(this.steamUser);

    this.loggedIn = false;
    this.gcReady = false;
    this.startedAt = Date.now();

    /** @type {Map<string, (match: any) => void>} */
    this._pendingMatches = new Map();

    this._wire();
  }

  _wire() {
    this.steamUser.on("loggedOn", () => {
      this.loggedIn = true;
      this.log.info("steam: logged on; launching CS2 game presence");
      this.steamUser.gamesPlayed(CS2_APP_ID, true);
    });

    this.steamUser.on("disconnected", (eresult, msg) => {
      this.loggedIn = false;
      this.gcReady = false;
      this.log.warn({ eresult, msg }, "steam: disconnected; relogin will happen automatically");
    });

    this.steamUser.on("error", (err) => {
      this.log.error({ err: err.message }, "steam-user error");
    });

    this.go.on("connectedToGC", () => {
      this.gcReady = true;
      this.log.info("gc: connected to CS Game Coordinator");
    });

    this.go.on("disconnectedFromGC", (reason) => {
      this.gcReady = false;
      this.log.warn({ reason }, "gc: disconnected");
    });

    this.go.on("debug", (msg) => {
      this.log.info({ msg }, "gc: debug");
    });

    this.steamUser.on("appLaunched", (appid) => {
      this.log.info({ appid }, "steam: appLaunched");
    });

    this.go.on("matchList", (matches) => {
      this.log.debug({ count: matches.length }, "gc: matchList event");
      for (const match of matches) {
        const id = String(match.matchid);
        const resolve = this._pendingMatches.get(id);
        if (resolve) {
          this._pendingMatches.delete(id);
          resolve(match);
        }
      }
    });
  }

  start() {
    this.log.info({ username: this.username }, "logging in to Steam");
    this.steamUser.logOn({
      accountName: this.username,
      password: this.password,
      twoFactorCode: SteamTotp.generateAuthCode(this.sharedSecret),
    });
  }

  status() {
    return {
      status: "ok",
      logged_in: this.loggedIn,
      gc_ready: this.gcReady,
      uptime_seconds: Math.floor((Date.now() - this.startedAt) / 1000),
    };
  }

  /**
   * Resolve a share code to full match info. Times out after `timeoutMs`.
   * Returns the raw match object from node-globaloffensive (caller extracts
   * relevant fields).
   */
  async getMatch(shareCode, { timeoutMs = 30000 } = {}) {
    if (!this.gcReady) throw new Error("GC not ready");

    const id = shareCodeMatchId(shareCode);

    if (this._pendingMatches.has(id)) {
      throw new Error(`already a pending request for matchId=${id}`);
    }

    return await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        this._pendingMatches.delete(id);
        reject(new Error(`gc timeout after ${timeoutMs}ms for shareCode=${shareCode}`));
      }, timeoutMs);

      this._pendingMatches.set(id, (match) => {
        clearTimeout(timeout);
        resolve(match);
      });

      try {
        this.go.requestGame(shareCode);
      } catch (err) {
        clearTimeout(timeout);
        this._pendingMatches.delete(id);
        reject(err);
      }
    });
  }
}

/**
 * Convert the raw globaloffensive Match into our gc-bridge response shape.
 * The demo URL lives on `roundstatsall.at(-1)?.map` (Valve overloads the
 * `map` field to hold the demo URL in the last roundstats entry).
 */
export function extractMatchInfo(match, shareCode) {
  const lastRoundStats = match.roundstatsall?.at(-1);
  const firstRoundStats = match.roundstatsall?.[0];
  const url = lastRoundStats?.map;
  const demoUrl =
    typeof url === "string" && /^https?:\/\//.test(url) ? url : null;

  // game_type is a CS2 gametype bitfield set by the matchmaking server. The
  // GC populates `reservation.game_type` only on the final roundstats entry
  // (round 0's reservation has it null).
  //   0x002 = Wingman (2v2)
  //   0x008 = ranked 5v5 (the same bit for both Premier and standard
  //           Competitive — `rankings[]` would tell them apart but Valve
  //           returns it empty for matches the bot wasn't a participant in).
  //
  // We can honestly classify wingman vs ranked-5v5 vs neither. Premier vs
  // Competitive is impossible from gc-bridge alone; the parser reads
  // `CCSPlayerController.m_iCompetitiveRankType` from the demo and refines
  // the label later. Return null for ranked-5v5 here so the UI shows "—"
  // during the queued/downloading window rather than a transient label.
  const gameType =
    lastRoundStats?.reservation?.game_type ?? firstRoundStats?.reservation?.game_type ?? null;

  let matchType = "unknown";
  if (gameType != null) {
    if (gameType & 0x002) matchType = "wingman";
    else if (gameType & 0x008) matchType = null;
  } else {
    // Fallback for matches where game_type is missing entirely.
    const playerCount = firstRoundStats?.reservation?.account_ids?.filter((id) => id !== 0)?.length;
    if (playerCount && playerCount <= 4) matchType = "wingman";
    else if (firstRoundStats != null) matchType = null;
  }

  return {
    match_id: String(match.matchid),
    share_code: shareCode,
    demo_url: demoUrl,
    played_at_unix: match.matchtime ?? null,
    map: typeof firstRoundStats?.map === "string" ? firstRoundStats.map : null,
    match_type: matchType,
  };
}
