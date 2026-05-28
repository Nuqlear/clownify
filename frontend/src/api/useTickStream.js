// Streaming consumer for the 2D-replay tick window.
//
// The backend serves `GET /api/match/:id/ticks/stream` as NDJSON: a `meta`
// line (events + per-round HUD context), then `frames` lines (every stored
// 8 Hz snapshot, no decimation, in tick order), then an `end` line. We read
// the body as it arrives so playback can start before the whole window has
// downloaded — and MatchReplay interpolates between frames for smooth motion.
//
// The shared `api` client (client.js) buffers the entire response body, so we
// can't reuse it here; this hook drives `fetch` + a stream reader directly.

import { useEffect, useState } from "react";

// Coalesce appended frames into at most one setState per this interval, so a
// long window streaming in ~25-frame batches doesn't re-render the replay
// dozens of times per second while it loads.
const FLUSH_MS = 100;

// status: "idle" | "loading" | "streaming" | "done" | "error"
export function useTickStream(matchId, start, end, enabled = true) {
  const [meta, setMeta] = useState(null);
  const [frames, setFrames] = useState([]);
  const [status, setStatus] = useState("idle");

  useEffect(() => {
    if (!enabled || matchId == null || start == null || end == null || end < start) {
      setMeta(null);
      setFrames([]);
      setStatus("idle");
      return undefined;
    }

    const ac = new AbortController();
    let cancelled = false;
    const pending = []; // frames decoded but not yet flushed to state
    let flushTimer = null;

    const flushNow = () => {
      flushTimer = null;
      if (cancelled || pending.length === 0) return;
      const batch = pending.splice(0, pending.length);
      setFrames((prev) => prev.concat(batch));
    };
    const scheduleFlush = () => {
      if (flushTimer == null) flushTimer = setTimeout(flushNow, FLUSH_MS);
    };

    setMeta(null);
    setFrames([]);
    setStatus("loading");

    const handleLine = (line) => {
      if (!line) return;
      const msg = JSON.parse(line);
      if (msg.type === "meta") {
        setMeta(msg);
        setStatus("streaming");
      } else if (msg.type === "frames") {
        for (const f of msg.frames) pending.push(f);
        scheduleFlush();
      }
      // "end" needs no per-line handling — the read loop terminating marks done.
    };

    (async () => {
      try {
        const url = `/api/match/${matchId}/ticks/stream?start=${start}&end=${end}`;
        const resp = await fetch(url, { credentials: "include", signal: ac.signal });
        if (!resp.ok || !resp.body) throw new Error(`HTTP ${resp.status}`);

        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          let nl;
          while ((nl = buf.indexOf("\n")) >= 0) {
            handleLine(buf.slice(0, nl).trim());
            buf = buf.slice(nl + 1);
          }
        }
        if (buf.trim()) handleLine(buf.trim());

        if (!cancelled) {
          if (flushTimer != null) clearTimeout(flushTimer);
          flushTimer = null;
          if (pending.length) {
            const batch = pending.splice(0, pending.length);
            setFrames((prev) => prev.concat(batch));
          }
          setStatus("done");
        }
      } catch (err) {
        if (!cancelled && err.name !== "AbortError") setStatus("error");
      }
    })();

    return () => {
      cancelled = true;
      ac.abort();
      if (flushTimer != null) clearTimeout(flushTimer);
    };
  }, [matchId, start, end, enabled]);

  return { meta, frames, status };
}
