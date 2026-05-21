// Map tab — radar PNG with toggleable event layers (kills, smokes,
// molotovs, flashes, HE, bomb plants, heatmap). Adds:
//   • Round multi-select chips. Click a round to toggle; with no rounds
//     selected, every round shows.
//   • Mouse-wheel zoom + drag-to-pan over the radar. Image + SVG share one
//     CSS transform so markers stay locked to the map.
//
// World-to-pixel calibration comes from /maps/map-data.json (shipped by
// `make maps` alongside the radar PNGs).

import { useMemo } from "react";
import { Card } from "../../components/ui/Card.jsx";
import { RoundFilter } from "../../components/RoundFilter.jsx";
import { RadarZoomControls } from "../../components/RadarZoomControls.jsx";
import { useMapData, buildProjection } from "../../lib/mapProjection.js";
import { useRadarZoom } from "../../lib/useRadarZoom.js";
import { codecs, useQueryState } from "../../lib/useQueryState.js";

// Custom codec for the layer-toggle CSV: an empty selection (every layer
// disabled) needs to survive the URL round-trip, so we serialize it as the
// sentinel "none" instead of dropping the param.
const layersCodec = {
  parse: (raw) => (raw === "none" ? [] : raw.split(",").map((s) => s.trim()).filter(Boolean)),
  serialize: (v) => (v.length === 0 ? "none" : v.join(",")),
  equal: (a, b) => {
    if (a.length !== b.length) return false;
    for (let i = 0; i < a.length; i += 1) if (a[i] !== b[i]) return false;
    return true;
  },
};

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

const DEFAULT_LAYERS = ["kills", "smokes", "molotovs", "plants"];

const CANVAS = 720;

export function MapTab({ match }) {
  // Persist layer toggles as a CSV of the currently-enabled layer keys. The
  // diff against DEFAULT_LAYERS is what shows up in the URL, so default
  // selections stay invisible.
  const [activeLayers, setActiveLayers] = useQueryState(
    "m_layers",
    DEFAULT_LAYERS,
    layersCodec,
  );
  const enabled = useMemo(() => {
    const set = new Set(activeLayers);
    return Object.fromEntries(LAYERS.map((l) => [l.key, set.has(l.key)]));
  }, [activeLayers]);
  const setEnabled = (next) => {
    setActiveLayers(LAYERS.filter((l) => next[l.key]).map((l) => l.key));
  };

  const [selectedRounds, setSelectedRounds] = useQueryState(
    "m_rounds",
    [],
    codecs.csvNumbers,
  );
  const radar = useRadarZoom({ canvas: CANVAS });
  const { zoom } = radar;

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
          <RadarZoomControls
            zoom={radar.zoom}
            zoomIn={radar.zoomIn}
            zoomOut={radar.zoomOut}
            reset={radar.reset}
            canZoomIn={radar.canZoomIn}
            canZoomOut={radar.canZoomOut}
          />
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
          ref={radar.containerRef}
          style={{
            position: "relative",
            width: CANVAS,
            height: CANVAS,
            margin: "0 auto",
            overflow: "hidden",
            cursor: radar.isPanning ? "grab" : "default",
          }}
          onMouseDown={radar.onMouseDown}
          onMouseMove={radar.onMouseMove}
          onMouseUp={radar.onMouseUp}
          onMouseLeave={radar.onMouseUp}
        >
          <div style={radar.transformStyle}>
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
