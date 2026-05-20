// Map tab — radar PNG with toggleable event layers (kills, smokes,
// molotovs, flashes, HE, bomb plants, heatmap). Adds:
//   • Round multi-select chips. Click a round to toggle; with no rounds
//     selected, every round shows.
//   • Mouse-wheel zoom + drag-to-pan over the radar. Image + SVG share one
//     CSS transform so markers stay locked to the map.
//
// World-to-pixel calibration comes from /maps/map-data.json (shipped by
// `make maps` alongside the radar PNGs).

import { useEffect, useMemo, useRef, useState } from "react";
import { Card } from "../../components/ui/Card.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { RoundFilter } from "../../components/RoundFilter.jsx";
import { useMapData, buildProjection } from "../../lib/mapProjection.js";

// Layer toggles. The "heatmap" layer is positional density of all kills.
const LAYERS = [
  { key: "kills",     label: "Kills" },
  { key: "smokes",    label: "Smokes" },
  { key: "molotovs",  label: "Molotov / Incendiary" },
  { key: "flashes",   label: "Flashes" },
  { key: "he",        label: "HE" },
  { key: "plants",    label: "Bomb plants" },
  { key: "heatmap",   label: "Position heatmap" },
];

const CANVAS = 720;
const ZOOM_MIN = 1;
const ZOOM_MAX = 4;
const ZOOM_STEP = 0.25;

export function MapTab({ match }) {
  const [enabled, setEnabled] = useState({
    kills: true,
    smokes: true,
    molotovs: true,
    flashes: false,
    he: false,
    plants: true,
    heatmap: false,
  });

  const [selectedRounds, setSelectedRounds] = useState([]);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const containerRef = useRef(null);
  const dragRef = useRef(null);

  const mapData = useMapData();

  const roundSet = useMemo(() => new Set(selectedRounds), [selectedRounds]);
  const roundFilter = (rn) => roundSet.size === 0 || roundSet.has(rn);

  // Fallback points if the map isn't in map-data.json — derived from all
  // visible events so the auto-fit at least covers them.
  const fallbackPoints = useMemo(() => {
    const out = [];
    for (const k of match.kills) if (k.victim_position) out.push(k.victim_position);
    for (const g of match.grenades) {
      if (g.land_position) out.push(g.land_position);
      else if (g.throw_position) out.push(g.throw_position);
    }
    return out;
  }, [match.kills, match.grenades]);

  const { project, calibrated } = useMemo(
    () => buildProjection({
      mapData,
      mapSlug: match.map,
      canvas: CANVAS,
      fallbackPoints,
    }),
    [mapData, match.map, fallbackPoints],
  );

  const onWheel = (e) => {
    e.preventDefault();
    const delta = e.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP;
    const next = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, zoom + delta));
    if (next === zoom) return;
    // Zoom toward the cursor: keep the world point under the cursor stationary.
    const rect = containerRef.current?.getBoundingClientRect();
    if (rect) {
      const cx = e.clientX - rect.left - CANVAS / 2;
      const cy = e.clientY - rect.top - CANVAS / 2;
      const ratio = next / zoom;
      setPan((p) => ({
        x: p.x - cx * (ratio - 1),
        y: p.y - cy * (ratio - 1),
      }));
    }
    setZoom(next);
  };

  const onMouseDown = (e) => {
    if (zoom <= 1) return;
    dragRef.current = { x: e.clientX - pan.x, y: e.clientY - pan.y };
  };
  const onMouseMove = (e) => {
    if (!dragRef.current) return;
    setPan({ x: e.clientX - dragRef.current.x, y: e.clientY - dragRef.current.y });
  };
  const onMouseUp = () => { dragRef.current = null; };

  const resetView = () => { setZoom(1); setPan({ x: 0, y: 0 }); };

  // Filter events by selected rounds.
  const visibleKills = match.kills.filter((k) => roundFilter(k.round_number));
  const visibleGrenades = match.grenades.filter((g) => roundFilter(g.round_number));
  const visibleRounds = match.rounds.filter((r) => roundFilter(r.round_number));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <Card>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 16, alignItems: "center" }}>
          <RoundFilter
            rounds={match.rounds}
            selected={selectedRounds}
            onChange={setSelectedRounds}
          />
          <div style={{ display: "flex", flexWrap: "wrap", gap: 14 }}>
            {LAYERS.map((l) => (
              <label key={l.key} className="row-tight" style={{ cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={enabled[l.key] ?? false}
                  onChange={(e) => setEnabled({ ...enabled, [l.key]: e.target.checked })}
                />
                <span>{l.label}</span>
              </label>
            ))}
          </div>
          <div style={{ flex: 1 }} />
          <div style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => { const n = Math.max(ZOOM_MIN, zoom - ZOOM_STEP); setZoom(n); if (n === 1) setPan({ x: 0, y: 0 }); }}
              disabled={zoom <= ZOOM_MIN}
            >−</Button>
            <span
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 12,
                minWidth: 40,
                textAlign: "center",
              }}
            >
              {zoom.toFixed(2)}×
            </span>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setZoom((z) => Math.min(ZOOM_MAX, z + ZOOM_STEP))}
              disabled={zoom >= ZOOM_MAX}
            >+</Button>
            <Button variant="ghost" size="sm" onClick={resetView}>reset</Button>
          </div>
        </div>
        {mapData !== null && !calibrated && (
          <div className="muted" style={{ marginTop: 10, fontSize: 12 }}>
            No radar calibration for <span className="mono">{match.map}</span> in{" "}
            <span className="mono">map-data.json</span> — events are auto-fitted.
          </div>
        )}
      </Card>

      <Card padded={false}>

        <div
          ref={containerRef}
          style={{
            position: "relative",
            width: CANVAS,
            height: CANVAS,
            margin: "0 auto",
            overflow: "hidden",
            cursor: zoom > 1 ? "grab" : "default",
          }}
          onWheel={onWheel}
          onMouseDown={onMouseDown}
          onMouseMove={onMouseMove}
          onMouseUp={onMouseUp}
          onMouseLeave={onMouseUp}
        >
          <div
            style={{
              position: "absolute",
              inset: 0,
              transformOrigin: "center center",
              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
            }}
          >
            <img
              src={`/maps/${match.map}.png`}
              alt={match.map}
              width={CANVAS}
              height={CANVAS}
              draggable={false}
              style={{ position: "absolute", inset: 0, opacity: 0.85, pointerEvents: "none" }}
              onError={(e) => { e.currentTarget.style.display = "none"; }}
            />
            <svg
              width={CANVAS}
              height={CANVAS}
              style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
            >
              {enabled.heatmap && <Heatmap kills={visibleKills} project={project} />}
              {enabled.kills && visibleKills.map((k) => {
                const p = project(k.victim_position);
                if (!p) return null;
                return (
                  <circle key={`k${k.id}`} cx={p[0]} cy={p[1]} r={3 / Math.max(1, zoom * 0.6)}
                          fill="var(--negative)" opacity={0.85} />
                );
              })}
              {enabled.smokes && visibleGrenades.filter((g) => g.grenade_type === "smoke").map((g) => {
                const p = project(g.land_position ?? g.throw_position);
                if (!p) return null;
                return (
                  <circle key={`s${g.id}`} cx={p[0]} cy={p[1]} r={14 / Math.max(1, zoom * 0.6)}
                          fill="rgba(155,155,155,0.25)" stroke="rgba(200,200,200,0.5)" />
                );
              })}
              {enabled.molotovs && visibleGrenades.filter(
                (g) => g.grenade_type === "molotov" || g.grenade_type === "incendiary"
              ).map((g) => {
                const p = project(g.land_position ?? g.throw_position);
                if (!p) return null;
                return (
                  <circle key={`m${g.id}`} cx={p[0]} cy={p[1]} r={10 / Math.max(1, zoom * 0.6)}
                          fill="rgba(220,120,40,0.35)" />
                );
              })}
              {enabled.flashes && visibleGrenades.filter((g) => g.grenade_type === "flashbang").map((g) => {
                const p = project(g.land_position ?? g.throw_position);
                if (!p) return null;
                return (
                  <circle key={`f${g.id}`} cx={p[0]} cy={p[1]} r={6 / Math.max(1, zoom * 0.6)}
                          fill="rgba(255,250,180,0.6)" />
                );
              })}
              {enabled.he && visibleGrenades.filter((g) => g.grenade_type === "hegrenade").map((g) => {
                const p = project(g.land_position ?? g.throw_position);
                if (!p) return null;
                return (
                  <circle key={`h${g.id}`} cx={p[0]} cy={p[1]} r={5 / Math.max(1, zoom * 0.6)}
                          fill="rgba(220,80,80,0.6)" />
                );
              })}
              {enabled.plants && visibleRounds.filter((r) => r.bomb_plant_position).map((r) => {
                const p = project(r.bomb_plant_position);
                if (!p) return null;
                return (
                  <g key={`p${r.round_number}`}>
                    <circle cx={p[0]} cy={p[1]} r={5 / Math.max(1, zoom * 0.6)} fill="var(--accent)" />
                    <text
                      x={p[0] + 6 / Math.max(1, zoom * 0.6)}
                      y={p[1] + 3 / Math.max(1, zoom * 0.6)}
                      fontSize={10 / Math.max(1, zoom * 0.6)}
                      fill="var(--accent)"
                    >
                      R{r.round_number}
                    </text>
                  </g>
                );
              })}
            </svg>
          </div>
          {zoom > 1 && (
            <div
              style={{
                position: "absolute",
                top: 8, right: 8,
                padding: "2px 6px",
                background: "var(--surface-2)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-xs)",
                fontFamily: "var(--font-mono)",
                fontSize: 9,
                color: "var(--fg-3)",
                pointerEvents: "none",
              }}
            >
              drag to pan · wheel to zoom
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}

function Heatmap({ kills, project }) {
  return (
    <g>
      {kills.map((k) => {
        const p = project(k.victim_position);
        if (!p) return null;
        return (
          <circle key={`hm${k.id}`} cx={p[0]} cy={p[1]} r={18}
                  fill="rgba(217,180,64,0.08)" />
        );
      })}
    </g>
  );
}
