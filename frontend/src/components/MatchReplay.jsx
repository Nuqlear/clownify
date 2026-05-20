// 2D replay player for a tick window — fetches all stored snapshots in the
// window once, then steps through them with a play/pause + scrubber.
// Snapshots are 8 Hz so playback at 1× plays one frame every 125 ms.
//
// Used by Highlights to give the user a "watch this moment" view even when
// the demo can't open in CS2.

import { useEffect, useMemo, useRef, useState } from "react";
import { useTickRange } from "../api/queries.js";
import { Button } from "./ui/Button.jsx";
import { Icon } from "./ui/Icon.jsx";
import { Loading } from "./Loading.jsx";
import { buildProjection, useMapData } from "../lib/mapProjection.js";

const CANVAS = 360;
const FRAME_INTERVAL_MS = 125; // 8 Hz playback = 1× speed
const SPEEDS = [0.5, 1, 2, 4];

export function MatchReplay({
  matchId,
  mapSlug,
  startTick,
  endTick,
  highlightedSteamId,
  players, // [{ steam_id, side_start, is_friend, display_name, alias, avatar_url }]
}) {
  const span = (endTick ?? 0) - (startTick ?? 0);
  // Snap the window outward by a small lead-in/out so the highlight has
  // context. Stored snapshots are at 8-tick stride so this is essentially free.
  const PAD = 64; // 1 second
  const safeStart = Math.max(0, (startTick ?? 0) - PAD);
  const safeEnd = (endTick ?? startTick ?? 0) + PAD;

  const enabled = matchId != null && startTick != null && endTick != null && span >= 0;
  const { data, isLoading, isError } = useTickRange(matchId, safeStart, safeEnd, enabled);
  const mapData = useMapData();

  const frames = data?.frames ?? [];

  const [frameIdx, setFrameIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);

  useEffect(() => { setFrameIdx(0); }, [matchId, startTick, endTick]);

  // RAF-driven playback. We advance to the next frame after FRAME_INTERVAL_MS / speed.
  useEffect(() => {
    if (!playing || frames.length === 0) return;
    const interval = FRAME_INTERVAL_MS / speed;
    const id = setInterval(() => {
      setFrameIdx((i) => {
        if (i >= frames.length - 1) {
          // Auto-pause at the end so the user can hit play again to repeat.
          setPlaying(false);
          return i;
        }
        return i + 1;
      });
    }, interval);
    return () => clearInterval(id);
  }, [playing, frames.length, speed]);

  const playerMap = useMemo(
    () => Object.fromEntries((players ?? []).map((p) => [p.steam_id, p])),
    [players],
  );

  // Compute auto-fit points if no calibrated map exists. We use the bounding
  // box of all positions across all frames.
  const allPositions = useMemo(() => {
    const out = [];
    for (const f of frames) for (const p of f.players) out.push({ x: p.x, y: p.y });
    return out;
  }, [frames]);

  const { project, calibrated } = useMemo(
    () => buildProjection({
      mapData,
      mapSlug,
      canvas: CANVAS,
      fallbackPoints: allPositions,
    }),
    [mapData, mapSlug, allPositions],
  );

  if (!enabled) return <div className="muted">replay unavailable for this highlight</div>;
  if (isLoading) return <Loading label="loading replay…" />;
  if (isError || frames.length === 0) {
    return <div className="muted" style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>no tick data stored for this match</div>;
  }

  const current = frames[Math.min(frameIdx, frames.length - 1)];
  const progress = frames.length > 1 ? frameIdx / (frames.length - 1) : 0;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div style={{ position: "relative", width: CANVAS, height: CANVAS, alignSelf: "center" }}>
        <img
          src={`/maps/${mapSlug}.png`}
          alt={mapSlug}
          width={CANVAS}
          height={CANVAS}
          style={{ position: "absolute", inset: 0, opacity: 0.7 }}
          onError={(e) => { e.currentTarget.style.display = "none"; }}
        />
        <svg
          width={CANVAS}
          height={CANVAS}
          style={{ position: "absolute", inset: 0 }}
        >
          {current.players.map((p) => {
            const pos = project({ x: p.x, y: p.y });
            if (!pos) return null;
            const meta = playerMap[p.steam_id];
            const isHL = p.steam_id === highlightedSteamId;
            const side = meta?.side_start;
            // Sides swap at half — we don't know which half we're in from the
            // tick alone without round-windows. Keep colour fixed to start-side
            // for simplicity (consistent with the rest of the UI).
            const fill = isHL
              ? "var(--accent)"
              : side === "T"
                ? "var(--orange-400)"
                : side === "CT"
                  ? "var(--info)"
                  : "var(--fg-3)";
            const yawRad = (p.yaw * Math.PI) / 180;
            const dx = Math.cos(yawRad) * 9;
            const dy = -Math.sin(yawRad) * 9;
            return (
              <g key={p.steam_id}>
                <line
                  x1={pos[0]} y1={pos[1]}
                  x2={pos[0] + dx} y2={pos[1] + dy}
                  stroke={fill}
                  strokeWidth={1.5}
                  opacity={0.8}
                />
                <circle
                  cx={pos[0]} cy={pos[1]} r={isHL ? 5 : 4}
                  fill={fill}
                  stroke={isHL ? "var(--fg-0)" : "rgba(0,0,0,0.5)"}
                  strokeWidth={isHL ? 1.5 : 1}
                />
              </g>
            );
          })}
        </svg>
        {!calibrated && (
          <div
            style={{
              position: "absolute",
              left: 8, bottom: 8,
              padding: "2px 6px",
              background: "var(--surface-2)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-xs)",
              fontFamily: "var(--font-mono)",
              fontSize: 9,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
            }}
          >
            auto-fit (no radar calibration)
          </div>
        )}
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            if (frameIdx >= frames.length - 1) setFrameIdx(0);
            setPlaying((v) => !v);
          }}
          style={{ padding: "4px 10px" }}
        >
          {playing ? (
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>❚❚ pause</span>
          ) : (
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>▶ play</span>
          )}
        </Button>
        <input
          type="range"
          min={0}
          max={frames.length - 1}
          value={frameIdx}
          onChange={(e) => { setPlaying(false); setFrameIdx(Number(e.target.value)); }}
          style={{ flex: 1, minWidth: 120 }}
          aria-label="replay scrubber"
        />
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
            minWidth: 56,
            textAlign: "right",
          }}
        >
          {frameIdx + 1}/{frames.length}
        </span>
        <select
          value={speed}
          onChange={(e) => setSpeed(Number(e.target.value))}
          style={{ fontFamily: "var(--font-mono)", fontSize: 11 }}
        >
          {SPEEDS.map((s) => (
            <option key={s} value={s}>{s}×</option>
          ))}
        </select>
      </div>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textAlign: "center",
        }}
      >
        tick {current.tick} · {Math.round(progress * 100)}% through window
      </div>
    </div>
  );
}
