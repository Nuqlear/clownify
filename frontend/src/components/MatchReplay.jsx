// 2D replay player for a highlight tick window.
//
// Backend returns frames (downsampled to fit) + kills/grenades/bomb_events
// across the rounds the window touches. We render the calibrated radar
// with one dot per alive player, kill markers at each victim position,
// grenade landing markers, and bomb plant/defuse markers.
//
// Dead-state precedence: stored `is_alive` (post-reparse) → fallback to
// "killed earlier this round" from the kills table.
//
// Sight direction comes from stored yaw (also post-reparse); pre-reparse
// matches all show yaw=0 so we fall back to a motion-derived heading.

import { useEffect, useMemo, useRef, useState } from "react";
import { useTickStream } from "../api/useTickStream.js";
import { Button } from "./ui/Button.jsx";
import { Icon } from "./ui/Icon.jsx";
import { WeaponIcon, TagIcon } from "./ui/WeaponIcon.jsx";
import { Loading } from "./Loading.jsx";
import { buildProjection, useMapData } from "../lib/mapProjection.js";
import { aliasTag, displayName } from "../lib/format.js";
import { teamTIsOnCtAt, playerSideAt } from "../lib/teams.js";

const CANVAS = 520;
const TICKS_PER_SECOND = 64;
const SPEEDS = [1, 2, 4, 8];
const DEFAULT_SPEED = 2;
const KILL_MARKER_DURATION_TICKS = 320; // 5s
const NADE_MARKER_DURATION_TICKS = 384; // 6s — smokes/molos linger anyway
const BOMB_MARKER_DURATION_TICKS = 480; // 7.5s — bomb events are pivotal
const PAD_TICKS = 128; // 2s lead-in/out
// CS2 Premier round live duration (1:55) and post-plant bomb timer.
const ROUND_LIVE_SECONDS = 115;
const BOMB_TIMER_SECONDS = 40;

const SIDE_COLORS = {
  T: "var(--orange-400)",
  CT: "var(--info)",
  unknown: "var(--fg-3)",
};
// The highlighted player gets a colour distinct from both side colours
// (T = orange-ish, CT = blue). Using --positive (green) reuses an existing
// theme token; the larger dot + outer ring keep them obvious even on
// players who happen to be on the same green-friendly map regions.
const HIGHLIGHT_COLOR = "var(--positive, #34D17C)";

const NADE_GLYPH = {
  smoke: { color: "#9aa0a6", label: "smoke" },
  smokegrenade: { color: "#9aa0a6", label: "smoke" },
  flashbang: { color: "#e6cf5a", label: "flash" },
  hegrenade: { color: "#d4574e", label: "he" },
  molotov: { color: "#d97a3c", label: "molly" },
  incgrenade: { color: "#d97a3c", label: "incendiary" },
  incendiary: { color: "#d97a3c", label: "incendiary" },
  decoy: { color: "#7ca5d4", label: "decoy" },
};

export function MatchReplay({
  matchId,
  mapSlug,
  startTick,
  endTick,
  highlightedSteamId,
  players,
}) {
  const safeStart = Math.max(0, (startTick ?? 0) - PAD_TICKS);
  const safeEnd = (endTick ?? startTick ?? 0) + PAD_TICKS;
  const enabled =
    matchId != null && startTick != null && endTick != null && safeEnd >= safeStart;

  const { meta, frames, status } = useTickStream(matchId, safeStart, safeEnd, enabled);
  const mapData = useMapData();

  const kills = meta?.kills ?? [];
  const grenades = meta?.grenades ?? [];
  const smokes = meta?.smokes ?? [];
  const damages = meta?.damages ?? [];
  const flashEvents = meta?.flashes ?? [];
  const bombEvents = meta?.bomb_events ?? [];
  const roundInfos = meta?.rounds ?? [];

  const firstTick = frames.length ? frames[0].tick : null;
  const lastBufferedTick = frames.length ? frames[frames.length - 1].tick : null;
  const windowEndTick = meta?.end_tick ?? lastBufferedTick;

  // Playback is a continuous float tick (the "playhead"); positions are
  // interpolated between the stored 8 Hz frames so motion stays smooth at
  // any speed regardless of the storage rate. No more frame-stepping.
  const [playheadTick, setPlayheadTick] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(DEFAULT_SPEED);

  // Latest frames buffer, read inside the rAF loop without re-binding the
  // effect every time a streamed batch lands.
  const framesRef = useRef(frames);
  framesRef.current = frames;

  // Reset when the window changes (new highlight / round).
  useEffect(() => {
    setPlayheadTick(null);
    setPlaying(false);
  }, [matchId, startTick, endTick]);

  // Anchor the playhead to the first frame once it streams in.
  useEffect(() => {
    if (playheadTick == null && firstTick != null) setPlayheadTick(firstTick);
  }, [playheadTick, firstTick]);

  // rAF playback: advance by wall-time × speed × tickrate. When the playhead
  // catches up to the buffered tail mid-stream it clamps and holds
  // ("buffering") until more frames arrive and the ceiling rises.
  useEffect(() => {
    if (!playing) return undefined;
    let raf = 0;
    let last = performance.now();
    const step = (ts) => {
      const dt = (ts - last) / 1000;
      last = ts;
      setPlayheadTick((t) => {
        if (t == null) return t;
        const fr = framesRef.current;
        if (fr.length === 0) return t;
        const ceil = fr[fr.length - 1].tick;
        const nt = t + dt * speed * TICKS_PER_SECOND;
        return nt > ceil ? ceil : nt;
      });
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed]);

  // Stop at the end once the whole window has finished streaming.
  useEffect(() => {
    if (
      playing &&
      status === "done" &&
      playheadTick != null &&
      lastBufferedTick != null &&
      playheadTick >= lastBufferedTick
    ) {
      setPlaying(false);
    }
  }, [playing, status, playheadTick, lastBufferedTick]);

  const playerMap = useMemo(
    () => Object.fromEntries((players ?? []).map((p) => [p.steam_id, p])),
    [players],
  );

  // Per-player motion heading (used when stored yaw is unavailable / 0).
  // Map: steam_id -> Array<heading-degrees>, one per frame. Computed from
  // the position delta between adjacent frames; static players keep the
  // previous heading. Length matches frames.length.
  const motionHeadings = useMemo(() => {
    const out = {};
    for (let i = 0; i < frames.length; i++) {
      const f = frames[i];
      for (const p of f.players) {
        let heading = out[p.steam_id]?.[i - 1];
        if (i > 0) {
          const prev = frames[i - 1].players.find((q) => q.steam_id === p.steam_id);
          if (prev) {
            const dx = p.x - prev.x;
            const dy = p.y - prev.y;
            const speedSq = dx * dx + dy * dy;
            if (speedSq > 0.5) { // ignore jitter
              heading = (Math.atan2(dy, dx) * 180) / Math.PI;
            }
          }
        }
        (out[p.steam_id] ??= [])[i] = heading;
      }
    }
    return out;
  }, [frames]);

  // Projection fallback bounds (only used for uncalibrated maps). Derived
  // from the stable meta events + the first frame — NOT the growing frames
  // buffer, so the auto-fit doesn't shift under the player mid-playback.
  const firstFrame = frames[0];
  const allPositions = useMemo(() => {
    const out = [];
    if (firstFrame) for (const p of firstFrame.players) out.push({ x: p.x, y: p.y });
    for (const k of kills) {
      if (k.victim_position) out.push(k.victim_position);
      if (k.killer_position) out.push(k.killer_position);
    }
    for (const g of grenades) {
      if (g.land_position) out.push(g.land_position);
      if (g.throw_position) out.push(g.throw_position);
    }
    for (const s of smokes) {
      if (s.center) out.push(s.center);
    }
    return out;
  }, [firstFrame, kills, grenades, smokes]);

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
  if (status === "error") {
    return <div className="muted" style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>failed to load replay</div>;
  }
  if (status === "done" && frames.length === 0) {
    return <div className="muted" style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>no tick data stored for this match</div>;
  }
  if (meta == null || frames.length === 0 || playheadTick == null) {
    return <Loading label="loading replay…" />;
  }

  // Interpolate player positions/angles between the two stored frames that
  // bracket the float playhead.
  const i0 = frameIndexAt(frames, playheadTick);
  const f0 = frames[i0];
  const f1 = frames[i0 + 1] ?? f0;
  const span = f1.tick - f0.tick;
  const alpha = span > 0 ? clamp01((playheadTick - f0.tick) / span) : 0;
  const f1ById = new Map(f1.players.map((p) => [p.steam_id, p]));
  const current = {
    tick: playheadTick,
    players: f0.players.map((p0) => {
      const p1 = f1ById.get(p0.steam_id) ?? p0;
      return {
        steam_id: p0.steam_id,
        x: lerp(p0.x, p1.x, alpha),
        y: lerp(p0.y, p1.y, alpha),
        z: lerp(p0.z, p1.z, alpha),
        yaw: lerpAngle(p0.yaw, p1.yaw, alpha),
        pitch: lerp(p0.pitch, p1.pitch, alpha),
        // Alive flag is discrete — snap to the leading frame rather than
        // blending it.
        is_alive: p0.is_alive,
      };
    }),
  };
  const currentTick = playheadTick;
  const buffering =
    playing && status !== "done" && lastBufferedTick != null && playheadTick >= lastBufferedTick - 1;

  // Dead-by-now: union of (kills before this tick this round) and
  // (snapshot is_alive=false). Pre-reparse rows have is_alive=true so the
  // kills set carries the load there.
  const deadByNow = new Set();
  for (const k of kills) {
    if (k.tick <= currentTick) deadByNow.add(k.victim_steam_id);
  }
  for (const p of current.players) {
    if (p.is_alive === false) deadByNow.add(p.steam_id);
  }

  const inWindowKills = kills.filter((k) => k.in_window !== false);
  const recentKills = inWindowKills.filter(
    (k) => k.tick <= currentTick && currentTick - k.tick <= KILL_MARKER_DURATION_TICKS,
  );
  // In-flight grenades: render the throw arc while the projectile is still
  // in the air (between tick_throw and the trajectory's last tick), plus a
  // brief tail so a thrown HE keeps its landing dot visible after impact.
  const inFlightGrenades = grenades.filter((g) => {
    const lastTick = g.trajectory?.length
      ? g.trajectory[g.trajectory.length - 1].tick ?? g.tick_throw
      : g.tick_throw;
    return (
      g.tick_throw <= currentTick && currentTick - lastTick <= NADE_MARKER_DURATION_TICKS
    );
  });
  // Active smokes — visible from deploy until expiry. Pre-deploy traces
  // would clutter the radar, so we wait until the cloud is actually out.
  const activeSmokes = smokes.filter(
    (s) => s.tick_deployed <= currentTick && (s.tick_expired == null || s.tick_expired >= currentTick),
  );
  const recentBombEvents = bombEvents.filter(
    (b) => b.tick <= currentTick && currentTick - b.tick <= BOMB_MARKER_DURATION_TICKS,
  );

  const elapsedSec = (currentTick - firstTick) / TICKS_PER_SECOND;
  const totalSec = ((windowEndTick ?? lastBufferedTick) - firstTick) / TICKS_PER_SECOND;

  // Pick the round the current frame sits in. Windows usually cover one
  // round but PAD_TICKS can leak into the freeze-time of the next, so we
  // also fall back to "closest round by start_tick" when no round contains
  // the tick outright. Empty rounds list (pre-reparse matches) → null HUD.
  const currentRound = pickCurrentRound(roundInfos, currentTick);
  const liveScore = computeLiveScore(currentRound, currentTick);
  const roundClock = computeRoundClock(currentRound, currentTick);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", alignItems: "flex-start", justifyContent: "center" }}>
        <div style={{ position: "relative", width: CANVAS, height: CANVAS }}>
          <img
            src={`/maps/${mapSlug}.png`}
            alt={mapSlug}
            width={CANVAS}
            height={CANVAS}
            style={{ position: "absolute", inset: 0, opacity: 0.55, filter: "saturate(0.8)" }}
            onError={(e) => { e.currentTarget.style.display = "none"; }}
          />
          <svg width={CANVAS} height={CANVAS} style={{ position: "absolute", inset: 0 }}>
            {/* Active smokes — filled grey blobs at their centre */}
            {activeSmokes.map((s, i) => {
              const c = s.center ? project(s.center) : null;
              if (!c) return null;
              // CS2 smokes are ~144 world units in radius. The radar
              // projection scale collapses ~85 world units / radar px, so
              // ~16 screen px on a 520px canvas reads about right.
              return (
                <g key={`s${i}`}>
                  <circle cx={c[0]} cy={c[1]} r={20}
                    fill="rgba(180,180,180,0.55)" stroke="rgba(220,220,220,0.85)" strokeWidth={1.5} />
                </g>
              );
            })}

            {/* Grenade trajectories + landing markers */}
            {inFlightGrenades.map((g, i) => {
              const meta = NADE_GLYPH[g.grenade_type?.toLowerCase()] ?? { color: "#aaa" };
              const traj = g.trajectory ?? [];
              const points = [];
              if (g.throw_position) {
                const p = project(g.throw_position);
                if (p) points.push(p);
              }
              for (const t of traj) {
                if (t.tick != null && t.tick > currentTick) break;
                const p = project({ x: t.x, y: t.y });
                if (p) points.push(p);
              }
              if (g.land_position && (traj.length === 0 || traj[traj.length - 1].tick <= currentTick)) {
                const p = project(g.land_position);
                if (p) points.push(p);
              }
              if (points.length < 2) return null;
              const polylinePts = points.map((p) => `${p[0]},${p[1]}`).join(" ");
              const head = points[points.length - 1];
              const tail = points[0];
              return (
                <g key={`g${i}`} opacity={0.85}>
                  <polyline points={polylinePts}
                    fill="none" stroke={meta.color} strokeWidth={1.5}
                    strokeDasharray="3 2" strokeLinejoin="round" />
                  {/* Throw origin dot (small) */}
                  <circle cx={tail[0]} cy={tail[1]} r={2.5} fill={meta.color} opacity={0.65} />
                  {/* Current/land position (bigger ring) */}
                  <circle cx={head[0]} cy={head[1]} r={5}
                    fill={meta.color} stroke="rgba(0,0,0,0.6)" strokeWidth={1} />
                </g>
              );
            })}

            {/* Bomb plant / defuse markers */}
            {recentBombEvents.map((b, i) => {
              const pos = b.position ? project(b.position) : null;
              if (!pos) return null;
              const age = currentTick - b.tick;
              const fade = Math.max(0.2, 1 - age / BOMB_MARKER_DURATION_TICKS);
              const isPlant = b.kind === "plant";
              const color = isPlant ? "var(--orange-400)" : "var(--info)";
              return (
                <g key={`b${i}`} opacity={fade}>
                  <circle cx={pos[0]} cy={pos[1]} r={14} fill="none" stroke={color} strokeWidth={2} />
                  <circle cx={pos[0]} cy={pos[1]} r={8} fill={color} opacity={0.5} />
                  <text
                    x={pos[0]} y={pos[1] - 18}
                    fill={color}
                    fontSize={11}
                    fontWeight={700}
                    textAnchor="middle"
                    fontFamily="var(--font-mono)"
                    paintOrder="stroke"
                    stroke="rgba(0,0,0,0.7)"
                    strokeWidth={2.5}
                  >
                    {isPlant ? "PLANT" : "DEFUSE"}
                  </text>
                </g>
              );
            })}

            {/* Kill markers */}
            {recentKills.map((k, i) => {
              const pos = k.victim_position ? project(k.victim_position) : null;
              if (!pos) return null;
              const age = currentTick - k.tick;
              const fade = 1 - age / KILL_MARKER_DURATION_TICKS;
              const r = 10 + (1 - fade) * 8;
              return (
                <g key={`k${i}`} opacity={Math.max(0.15, fade)}>
                  <circle cx={pos[0]} cy={pos[1]} r={r}
                    fill="none" stroke="var(--danger, #d4574e)" strokeWidth={1.5} />
                  <line x1={pos[0] - 6} y1={pos[1] - 6} x2={pos[0] + 6} y2={pos[1] + 6}
                    stroke="var(--danger, #d4574e)" strokeWidth={2} />
                  <line x1={pos[0] + 6} y1={pos[1] - 6} x2={pos[0] - 6} y2={pos[1] + 6}
                    stroke="var(--danger, #d4574e)" strokeWidth={2} />
                </g>
              );
            })}

            {/* Players (alive only) */}
            {current.players
              .filter((p) => !deadByNow.has(p.steam_id))
              .map((p) => {
                const pos = project({ x: p.x, y: p.y });
                if (!pos) return null;
                const meta = playerMap[p.steam_id];
                const isHL = p.steam_id === highlightedSteamId;
                // Colour by the player's side IN THIS ROUND, not their
                // match-start side — sides flip at halftime/OT, so a player
                // who started CT but is now on T (and e.g. planting the bomb)
                // must show orange, not blue. currentRound is null on
                // pre-reparse matches with no round data, in which case
                // playerSideAt falls back to side_start unchanged.
                const side =
                  playerSideAt(meta?.side_start, currentRound?.round_number) ?? "unknown";
                const baseColor = SIDE_COLORS[side] ?? SIDE_COLORS.unknown;
                const fill = isHL ? HIGHLIGHT_COLOR : baseColor;
                const stroke = isHL ? "var(--fg-0)" : "rgba(0,0,0,0.7)";
                const yawDeg = p.yaw && p.yaw !== 0 ? p.yaw : motionHeadings[p.steam_id]?.[i0];
                const hasYaw = Number.isFinite(yawDeg);
                const yawRad = hasYaw ? (yawDeg * Math.PI) / 180 : 0;
                const armLen = isHL ? 13 : 11;
                const dx = hasYaw ? Math.cos(yawRad) * armLen : 0;
                const dy = hasYaw ? -Math.sin(yawRad) * armLen : 0;
                const r = isHL ? 7 : 5;
                const name = meta ? (aliasTag(meta) ?? displayName(meta)) : null;
                return (
                  <g key={p.steam_id}>
                    {isHL && (
                      <circle cx={pos[0]} cy={pos[1]} r={r + 5}
                        fill="none" stroke={HIGHLIGHT_COLOR} strokeWidth={1.5} opacity={0.5} />
                    )}
                    {hasYaw && (
                      <line
                        x1={pos[0]} y1={pos[1]}
                        x2={pos[0] + dx} y2={pos[1] + dy}
                        stroke={fill}
                        strokeWidth={isHL ? 2.5 : 2}
                        opacity={0.95}
                      />
                    )}
                    <circle cx={pos[0]} cy={pos[1]} r={r}
                      fill={fill} stroke={stroke} strokeWidth={isHL ? 2 : 1} />
                    {name && (
                      <text
                        x={pos[0]} y={pos[1] - r - 4}
                        fill={isHL ? "var(--fg-0)" : meta?.is_friend ? "var(--fg-1)" : "var(--fg-2)"}
                        fontSize={isHL ? 11 : 10}
                        fontWeight={isHL ? 700 : meta?.is_friend ? 600 : 400}
                        textAnchor="middle"
                        fontFamily="var(--font-mono)"
                        paintOrder="stroke"
                        stroke="rgba(0,0,0,0.8)"
                        strokeWidth={2.5}
                        style={{ pointerEvents: "none" }}
                      >
                        {name}
                      </text>
                    )}
                  </g>
                );
              })}

            {/* Dead-player ghosts: last known position with an X */}
            {current.players
              .filter((p) => deadByNow.has(p.steam_id))
              .map((p) => {
                const pos = project({ x: p.x, y: p.y });
                if (!pos) return null;
                return (
                  <g key={`d${p.steam_id}`} opacity={0.35}>
                    <line x1={pos[0] - 4} y1={pos[1] - 4} x2={pos[0] + 4} y2={pos[1] + 4}
                      stroke="var(--fg-3)" strokeWidth={1.5} />
                    <line x1={pos[0] + 4} y1={pos[1] - 4} x2={pos[0] - 4} y2={pos[1] + 4}
                      stroke="var(--fg-3)" strokeWidth={1.5} />
                  </g>
                );
              })}
          </svg>
          {liveScore && (
            <ScoreClockChip
              roundNumber={currentRound.round_number}
              score={liveScore}
              clock={roundClock}
            />
          )}
          {!calibrated && (
            <div style={overlayChip}>auto-fit (no radar calibration)</div>
          )}
          {buffering && (
            <div style={{ ...overlayChip, right: 8, left: "auto" }}>
              buffering…
            </div>
          )}
        </div>

        <EventLog
          kills={inWindowKills}
          bombEvents={bombEvents}
          damages={damages}
          flashEvents={flashEvents}
          currentTick={currentTick}
          startTick={frames[0].tick}
          playerMap={playerMap}
          height={CANVAS}
        />
      </div>

      {/* Transport */}
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            const atEnd =
              status === "done" && lastBufferedTick != null && playheadTick >= lastBufferedTick;
            if (atEnd) setPlayheadTick(firstTick);
            setPlaying((v) => !v);
          }}
          style={{ padding: "4px 10px" }}
        >
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>
            {playing ? "❚❚ pause" : "▶ play"}
          </span>
        </Button>
        <input
          type="range"
          min={firstTick}
          max={windowEndTick ?? lastBufferedTick}
          step={1}
          value={playheadTick}
          onChange={(e) => {
            setPlaying(false);
            const v = Number(e.target.value);
            // Can't seek past what's buffered — clamp so the thumb tracks
            // the available footage (and visualises buffering progress).
            setPlayheadTick(lastBufferedTick != null ? Math.min(v, lastBufferedTick) : v);
          }}
          style={{ flex: 1, minWidth: 200 }}
          aria-label="replay scrubber"
        />
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            fontVariantNumeric: "tabular-nums",
            color: "var(--fg-3)",
            minWidth: 86,
            textAlign: "right",
          }}
        >
          {elapsedSec.toFixed(1)}s / {totalSec.toFixed(1)}s
        </span>
        <select
          value={speed}
          onChange={(e) => setSpeed(Number(e.target.value))}
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            background: "var(--surface-2)",
            color: "var(--fg-1)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-xs)",
            padding: "3px 6px",
          }}
        >
          {SPEEDS.map((s) => (
            <option key={s} value={s}>{s}×</option>
          ))}
        </select>
      </div>
    </div>
  );
}

const overlayChip = {
  position: "absolute",
  left: 8,
  bottom: 8,
  padding: "2px 6px",
  background: "var(--surface-2)",
  border: "1px solid var(--border)",
  borderRadius: "var(--radius-xs)",
  fontFamily: "var(--font-mono)",
  fontSize: 9,
  color: "var(--fg-3)",
  textTransform: "uppercase",
  letterSpacing: "0.08em",
};

const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
const lerp = (a, b, t) => a + (b - a) * t;

// Shortest-arc angle interpolation (degrees) — avoids a 359°→1° spin going
// the long way round.
function lerpAngle(a, b, t) {
  const d = ((b - a + 540) % 360) - 180;
  return a + d * t;
}

// Largest index i with frames[i].tick <= tick (frames are ascending by
// tick). The bracketing pair is (frames[i], frames[i+1]).
function frameIndexAt(frames, tick) {
  let lo = 0;
  let hi = frames.length - 1;
  let ans = 0;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (frames[mid].tick <= tick) {
      ans = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return ans;
}

function pickCurrentRound(rounds, tick) {
  if (!rounds || rounds.length === 0) return null;
  for (const r of rounds) {
    const s = r.start_tick;
    const e = r.end_tick;
    if (s != null && e != null && tick >= s && tick <= e) return r;
  }
  // Fallback: closest round by start_tick. Replay PAD_TICKS can spill into
  // the next round's freeze-time, but the surrounding context the user
  // cares about is still the round the highlight belongs to.
  let best = rounds[0];
  let bestDist = Infinity;
  for (const r of rounds) {
    const anchor = r.start_tick ?? r.end_tick;
    if (anchor == null) continue;
    const d = Math.abs(tick - anchor);
    if (d < bestDist) { bestDist = d; best = r; }
  }
  return best;
}

function computeLiveScore(round, tick) {
  if (!round) return null;
  let t = round.team_t_score_before;
  let ct = round.team_ct_score_before;
  // If the round has already ended at this tick, bump the team-identity
  // total so the chip reflects the final scoreline of the round we just
  // watched (kill clip ends with the round-winning kill → chip ticks over).
  if (round.end_tick != null && tick >= round.end_tick && round.winner_side) {
    const flipped = teamTIsOnCtAt(round.round_number);
    const teamTWon = round.winner_side === (flipped ? "CT" : "T");
    if (teamTWon) t += 1;
    else ct += 1;
  }
  return { teamT: t, teamCt: ct };
}

function computeRoundClock(round, tick) {
  if (!round || round.start_tick == null) return null;
  // Pre-freeze-end: clock hasn't started.
  if (tick < round.start_tick) {
    return { seconds: ROUND_LIVE_SECONDS, mode: "live" };
  }
  // Round is over — clamp to 0:00 unless we're mid-defuse animation.
  if (round.end_tick != null && tick > round.end_tick) {
    return { seconds: 0, mode: round.bomb_plant_tick != null ? "bomb" : "live" };
  }
  if (round.bomb_plant_tick != null && tick >= round.bomb_plant_tick) {
    const rem = BOMB_TIMER_SECONDS - (tick - round.bomb_plant_tick) / TICKS_PER_SECOND;
    return { seconds: Math.max(0, rem), mode: "bomb" };
  }
  const rem = ROUND_LIVE_SECONDS - (tick - round.start_tick) / TICKS_PER_SECOND;
  return { seconds: Math.max(0, rem), mode: "live" };
}

function formatClock(seconds) {
  const total = Math.max(0, Math.ceil(seconds));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function ScoreClockChip({ roundNumber, score, clock }) {
  const isBomb = clock?.mode === "bomb";
  return (
    <div style={scoreClockShell}>
      <span style={{ ...scoreCell, color: "var(--orange-400)" }}>{score.teamT}</span>
      <div style={scoreClockMid}>
        <span style={scoreClockRound}>R{roundNumber}</span>
        <span
          style={{
            ...scoreClockTime,
            color: isBomb ? "var(--danger, #d4574e)" : "var(--fg-1)",
          }}
        >
          {isBomb ? "💣 " : ""}{formatClock(clock?.seconds ?? 0)}
        </span>
      </div>
      <span style={{ ...scoreCell, color: "var(--info)" }}>{score.teamCt}</span>
    </div>
  );
}

const scoreClockShell = {
  position: "absolute",
  top: 8,
  left: "50%",
  transform: "translateX(-50%)",
  display: "flex",
  alignItems: "center",
  gap: 10,
  padding: "4px 10px",
  background: "rgba(20, 22, 28, 0.85)",
  border: "1px solid var(--border)",
  borderRadius: "var(--radius-sm, 6px)",
  fontFamily: "var(--font-mono)",
  fontVariantNumeric: "tabular-nums",
  pointerEvents: "none",
};
const scoreCell = {
  fontSize: 18,
  fontWeight: 700,
  minWidth: 18,
  textAlign: "center",
  paintOrder: "stroke",
  textShadow: "0 0 4px rgba(0,0,0,0.7)",
};
const scoreClockMid = {
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  lineHeight: 1.1,
};
const scoreClockRound = {
  fontSize: 9,
  color: "var(--fg-3)",
  textTransform: "uppercase",
  letterSpacing: "0.08em",
};
const scoreClockTime = {
  fontSize: 13,
  fontWeight: 600,
};

function EventLog({ kills, bombEvents, damages, flashEvents, currentTick, startTick, playerMap, height }) {
  // Merge every event type into one chronological list.
  const events = useMemo(() => {
    const out = [];
    for (const k of kills) out.push({ kind: "kill", tick: k.tick, payload: k });
    for (const b of bombEvents) out.push({ kind: b.kind, tick: b.tick, payload: b });
    // Combine damage rows from the same nade-detonation into one entry per
    // (attacker, weapon, tick). awpy emits a damage event per HP-tick of
    // burn damage; rolling them up to "X did 42 to Y w/ molotov" keeps the
    // log readable.
    const dmgByKey = new Map();
    for (const d of damages ?? []) {
      const key = `${d.tick}|${d.attacker_steam_id ?? ""}|${d.victim_steam_id}|${d.weapon ?? ""}`;
      const cur = dmgByKey.get(key);
      if (cur) cur.damage += d.damage;
      else dmgByKey.set(key, { ...d });
    }
    for (const d of dmgByKey.values()) out.push({ kind: "damage", tick: d.tick, payload: d });
    for (const f of flashEvents ?? []) {
      // Only log flashes that actually blinded someone meaningfully.
      const meaningful = (f.affected ?? []).filter((a) => a.duration >= 1.0);
      if (meaningful.length === 0) continue;
      out.push({ kind: "flash", tick: f.tick, payload: { ...f, affected: meaningful } });
    }
    out.sort((a, b) => a.tick - b.tick);
    return out;
  }, [kills, bombEvents, damages, flashEvents]);

  return (
    <div style={{ ...logShell, maxHeight: height }}>
      <div style={logHeader}>events · {events.length}</div>
      {events.length === 0 ? (
        <div style={{ padding: 12, color: "var(--fg-3)", fontSize: 11, fontFamily: "var(--font-mono)" }}>
          no events in this window
        </div>
      ) : (
        <div style={{ maxHeight: height - 32, overflowY: "auto" }}>
          {events.map((ev, i) => (
            <EventRow
              key={i}
              event={ev}
              currentTick={currentTick}
              startTick={startTick}
              playerMap={playerMap}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function EventRow({ event, currentTick, startTick, playerMap }) {
  const sec = (event.tick - startTick) / TICKS_PER_SECOND;
  const seen = event.tick <= currentTick;
  const opacity = seen ? 1 : 0.5;
  const baseColor = seen ? "var(--fg-1)" : "var(--fg-3)";

  if (event.kind === "kill") {
    const k = event.payload;
    const killer = k.killer_steam_id ? playerMap[k.killer_steam_id] : null;
    const victim = playerMap[k.victim_steam_id];
    const killerName = killer ? (aliasTag(killer) ?? displayName(killer)) : "?";
    const victimName = victim ? (aliasTag(victim) ?? displayName(victim)) : "?";
    return (
      <div style={{ ...rowShell, color: baseColor, opacity }}>
        <span style={tsCell}>{sec.toFixed(1)}s</span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <span style={{ color: seen ? "var(--accent)" : "inherit" }}>{killerName}</span>
          <span style={{ color: "var(--fg-3)" }}>→</span>
          <span style={{ color: seen ? "var(--danger, #d4574e)" : "inherit" }}>{victimName}</span>
          {k.weapon && (
            <span style={{ color: seen ? "var(--fg-2)" : "inherit", display: "inline-flex", alignItems: "center" }}>
              <WeaponIcon weapon={k.weapon} size={14} />
            </span>
          )}
          {k.headshot && (
            <span style={{ color: seen ? "var(--warning, #d4a93b)" : "inherit", display: "inline-flex", alignItems: "center" }}>
              <TagIcon name="headshot" size={11} title="headshot" />
            </span>
          )}
        </span>
      </div>
    );
  }

  if (event.kind === "plant" || event.kind === "defuse") {
    const isPlant = event.kind === "plant";
    const actor = event.payload.steam_id ? playerMap[event.payload.steam_id] : null;
    const actorName = actor ? (aliasTag(actor) ?? displayName(actor)) : "?";
    const tone = isPlant ? "var(--orange-400)" : "var(--info)";
    return (
      <div style={{ ...rowShell, color: baseColor, opacity }}>
        <span style={tsCell}>{sec.toFixed(1)}s</span>
        <span>
          <span style={{ color: seen ? tone : "inherit", fontWeight: 700 }}>
            {isPlant ? "PLANT" : "DEFUSE"}
          </span>
          <span style={{ color: "var(--fg-3)" }}> · </span>
          <span style={{ color: seen ? "var(--fg-1)" : "inherit" }}>{actorName}</span>
        </span>
      </div>
    );
  }

  if (event.kind === "damage") {
    const d = event.payload;
    const attacker = d.attacker_steam_id ? playerMap[d.attacker_steam_id] : null;
    const victim = playerMap[d.victim_steam_id];
    const attackerName = attacker ? (aliasTag(attacker) ?? displayName(attacker)) : "?";
    const victimName = victim ? (aliasTag(victim) ?? displayName(victim)) : "?";
    return (
      <div style={{ ...rowShell, color: baseColor, opacity }}>
        <span style={tsCell}>{sec.toFixed(1)}s</span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <span style={{ color: seen ? "var(--accent)" : "inherit" }}>{attackerName}</span>
          <span style={{ color: "var(--fg-3)" }}>{d.damage} dmg →</span>
          <span style={{ color: seen ? "var(--fg-1)" : "inherit" }}>{victimName}</span>
          {d.weapon && (
            <span style={{ color: seen ? "var(--fg-2)" : "inherit", display: "inline-flex", alignItems: "center" }}>
              <WeaponIcon weapon={d.weapon} size={14} />
            </span>
          )}
        </span>
      </div>
    );
  }

  if (event.kind === "flash") {
    const f = event.payload;
    const thrower = f.thrower_steam_id ? playerMap[f.thrower_steam_id] : null;
    const throwerName = thrower ? (aliasTag(thrower) ?? displayName(thrower)) : "?";
    const enemies = f.affected.filter((a) => !a.is_teammate);
    const teamies = f.affected.filter((a) => a.is_teammate);
    const nameOf = (sid) => {
      const p = playerMap[sid];
      return p ? (aliasTag(p) ?? displayName(p)) : "?";
    };
    const renderGroup = (list, tone) =>
      list
        .slice()
        .sort((a, b) => b.duration - a.duration)
        .map((a, i) => (
          <span key={a.steam_id ?? i} style={{ color: seen ? tone : "inherit" }}>
            {i > 0 ? ", " : ""}
            {nameOf(a.steam_id)} ({a.duration.toFixed(1)}s)
          </span>
        ));
    return (
      <div style={{ ...rowShell, color: baseColor, opacity }}>
        <span style={tsCell}>{sec.toFixed(1)}s</span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <span style={{ color: seen ? "var(--accent)" : "inherit" }}>{throwerName}</span>
          <span style={{ color: seen ? "var(--fg-2)" : "inherit", display: "inline-flex", alignItems: "center" }}>
            <WeaponIcon weapon="flashbang" size={14} />
          </span>
          {enemies.length > 0 && (
            <span style={{ display: "inline-flex", flexWrap: "wrap" }}>
              {renderGroup(enemies, "var(--positive)")}
            </span>
          )}
          {teamies.length > 0 && (
            <span style={{ display: "inline-flex", flexWrap: "wrap" }}>
              <span style={{ color: "var(--fg-3)", marginRight: 4 }}>{enemies.length > 0 ? "· ally" : "ally"}</span>
              {renderGroup(teamies, "var(--danger, #d4574e)")}
            </span>
          )}
        </span>
      </div>
    );
  }
  return null;
}

const logShell = {
  width: 280,
  minWidth: 240,
  background: "var(--surface-2)",
  border: "1px solid var(--border)",
  borderRadius: "var(--radius-md)",
  overflow: "hidden",
};
const logHeader = {
  padding: "6px 10px",
  borderBottom: "1px solid var(--border)",
  fontFamily: "var(--font-mono)",
  fontSize: 10,
  color: "var(--fg-3)",
  textTransform: "uppercase",
  letterSpacing: "0.08em",
};
const rowShell = {
  display: "grid",
  gridTemplateColumns: "44px 1fr",
  gap: 8,
  padding: "6px 10px",
  fontSize: 12,
  fontFamily: "var(--font-mono)",
  borderBottom: "1px solid var(--border)",
};
const tsCell = {
  fontVariantNumeric: "tabular-nums",
  color: "var(--fg-3)",
};
