// app.js — express app builder. Pure HTTP wiring; no process bootstrap, no
// listen, no env reads. Lives in its own file so tests can mount the app
// against a mock gc client and ephemeral port without going through the
// full Steam-login bootstrap in server.js.

import express from "express";
import pinoHttp from "pino-http";

import { extractMatchInfo } from "./gc-client.js";

/**
 * Build the express app.
 * @param {object} opts
 * @param {object|null} opts.gc  GCClient instance, or null for "no-login" mode.
 * @param {object} opts.log      pino logger (the route handlers use it for
 *                               error logging; pino-http uses it for access logs).
 */
export function createApp({ gc, log }) {
  const app = express();
  app.use(express.json({ limit: "32kb" }));
  app.use(pinoHttp({ logger: log, autoLogging: { ignore: (req) => req.url === "/health" } }));

  app.get("/health", (_req, res) => {
    if (gc == null) {
      return res.json({
        status: "ok",
        logged_in: false,
        gc_ready: false,
        mode: "no-login",
        uptime_seconds: Math.floor(process.uptime()),
      });
    }
    res.json(gc.status());
  });

  app.post("/match-info-raw", async (req, res) => {
    // Diagnostic endpoint: returns the GC's full Match object so we can
    // inspect protocol changes (e.g. where the map name lives after a
    // CS2 patch reshapes the schema).
    if (gc == null) {
      return res.status(503).json({ error: "no-login mode" });
    }
    const shareCode = (req.body || {}).share_code;
    if (typeof shareCode !== "string" || shareCode.length === 0) {
      return res.status(400).json({ error: "share_code required" });
    }
    try {
      const match = await gc.getMatch(shareCode);
      // JSON.stringify can't serialize bigint or Long-style objects natively;
      // coerce them to strings so the response is inspectable.
      return res.json(
        JSON.parse(
          JSON.stringify(match, (k, v) => {
            if (typeof v === "bigint") return v.toString();
            if (v && typeof v === "object" && "low" in v && "high" in v && Object.keys(v).length <= 3) {
              return { __long: true, low: v.low, high: v.high };
            }
            return v;
          }),
        ),
      );
    } catch (err) {
      log.error({ err: err.message, shareCode }, "match-info-raw failed");
      return res.status(500).json({ error: err.message });
    }
  });

  app.post("/match-info", async (req, res) => {
    if (gc == null) {
      return res.status(503).json({ error: "no-login mode: Steam bot credentials not configured" });
    }
    const shareCode = (req.body || {}).share_code;
    if (typeof shareCode !== "string" || shareCode.length === 0) {
      return res.status(400).json({ error: "share_code required" });
    }

    try {
      const match = await gc.getMatch(shareCode);
      if (match == null) {
        return res.status(404).json({ error: "no match info returned" });
      }
      return res.json(extractMatchInfo(match, shareCode));
    } catch (err) {
      if (/GC not ready/i.test(err.message)) {
        return res.status(503).json({ error: "gc not ready" });
      }
      log.error({ err: err.message, shareCode }, "match-info failed");
      return res.status(500).json({ error: err.message });
    }
  });

  return app;
}
