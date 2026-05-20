// Map tab — radar PNG with toggleable event layers (kills, smokes,
// molotovs, flashes, HE, bomb plants, heatmap).
//
// World-to-pixel calibration is per-map and lives in CS2's
// `<map>_radar.txt`. We don't ship those constants yet (the spec defers
// the asset pipeline — see backend/app/static/maps/README.md). Until
// calibrated, we auto-fit world coordinates to the visible canvas so the
// layout is visually plausible; positions won't line up with the radar
// PNG features. The UI surfaces a caveat banner when uncalibrated.

import { useMemo, useState } from "react";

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

// Hand-calibrated transforms. Populate as radar PNGs land — keys must match
// `Match.map`. {pos_x, pos_y, scale} are the same constants CS2's
// <map>_radar.txt uses: world → image is (world - pos) / scale.
const RADAR_TRANSFORMS = {
  // de_mirage: { pos_x: -3230, pos_y: 1713, scale: 5.0 },
  // de_dust2:  { pos_x: -2476, pos_y: 3239, scale: 4.4 },
};

const CANVAS = 720;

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

  const transform = RADAR_TRANSFORMS[match.map];

  // If we don't have a calibrated transform, we still want SOMETHING on
  // screen — auto-fit the bounding box of all events. This is the "honest
  // approximation" mode flagged in the banner below.
  const fallbackProjection = useMemo(
    () => buildFallbackProjection(match),
    [match],
  );

  const project = (pos) => {
    if (!pos) return null;
    if (transform) {
      const x = (pos.x - transform.pos_x) / transform.scale;
      const y = (pos.y - transform.pos_y) / transform.scale;
      return [x, y];
    }
    return fallbackProjection(pos);
  };

  return (
    <>
      <div className="card">
        <div className="row">
          {LAYERS.map((l) => (
            <label key={l.key} className="row-tight">
              <input
                type="checkbox"
                checked={enabled[l.key] ?? false}
                onChange={(e) => setEnabled({ ...enabled, [l.key]: e.target.checked })}
              />
              <span>{l.label}</span>
            </label>
          ))}
        </div>
        {!transform && (
          <div className="muted" style={{ marginTop: 10, fontSize: 12 }}>
            No radar calibration for <span className="mono">{match.map}</span> yet — events
            are auto-fitted to the canvas. Markers won't line up with map
            features until the per-map transform constants are added.
          </div>
        )}
      </div>

      <div className="card">
        <div style={{ position: "relative", width: CANVAS, height: CANVAS, margin: "0 auto" }}>
          <img
            src={`/static/maps/${match.map}.png`}
            alt={match.map}
            width={CANVAS}
            height={CANVAS}
            style={{ position: "absolute", inset: 0, opacity: 0.85 }}
            onError={(e) => { e.currentTarget.style.display = "none"; }}
          />
          <svg
            width={CANVAS}
            height={CANVAS}
            style={{ position: "absolute", inset: 0 }}
          >
            {enabled.heatmap && <Heatmap kills={match.kills} project={project} />}
            {enabled.kills && match.kills.map((k) => {
              const p = project(k.victim_position);
              if (!p) return null;
              return (
                <circle key={`k${k.id}`} cx={p[0]} cy={p[1]} r={3}
                        fill="var(--loss)" opacity={0.85} />
              );
            })}
            {enabled.smokes && match.grenades.filter((g) => g.grenade_type === "smoke").map((g) => {
              const p = project(g.land_position);
              if (!p) return null;
              return (
                <circle key={`s${g.id}`} cx={p[0]} cy={p[1]} r={14}
                        fill="rgba(155,155,155,0.25)" stroke="rgba(200,200,200,0.5)" />
              );
            })}
            {enabled.molotovs && match.grenades.filter(
              (g) => g.grenade_type === "molotov" || g.grenade_type === "incendiary"
            ).map((g) => {
              const p = project(g.land_position);
              if (!p) return null;
              return (
                <circle key={`m${g.id}`} cx={p[0]} cy={p[1]} r={10}
                        fill="rgba(220,120,40,0.35)" />
              );
            })}
            {enabled.flashes && match.grenades.filter((g) => g.grenade_type === "flashbang").map((g) => {
              const p = project(g.land_position) ?? project(g.throw_position);
              if (!p) return null;
              return (
                <circle key={`f${g.id}`} cx={p[0]} cy={p[1]} r={6}
                        fill="rgba(255,250,180,0.6)" />
              );
            })}
            {enabled.he && match.grenades.filter((g) => g.grenade_type === "hegrenade").map((g) => {
              const p = project(g.land_position);
              if (!p) return null;
              return (
                <circle key={`h${g.id}`} cx={p[0]} cy={p[1]} r={5}
                        fill="rgba(220,80,80,0.6)" />
              );
            })}
            {enabled.plants && match.rounds.filter((r) => r.bomb_plant_position).map((r) => {
              const p = project(r.bomb_plant_position);
              if (!p) return null;
              return (
                <g key={`p${r.round_number}`}>
                  <circle cx={p[0]} cy={p[1]} r={5} fill="var(--accent)" />
                  <text x={p[0] + 6} y={p[1] + 3} fontSize={10} fill="var(--accent)">R{r.round_number}</text>
                </g>
              );
            })}
          </svg>
        </div>
      </div>
    </>
  );
}

function Heatmap({ kills, project }) {
  // Cheap dot-density: render every kill position as a translucent blob.
  // Cumulative alpha gives a heat-like effect without a real density kernel.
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

function buildFallbackProjection(match) {
  const xs = [];
  const ys = [];
  for (const k of match.kills) {
    if (k.victim_position) { xs.push(k.victim_position.x); ys.push(k.victim_position.y); }
  }
  for (const g of match.grenades) {
    if (g.land_position) { xs.push(g.land_position.x); ys.push(g.land_position.y); }
  }
  if (xs.length === 0) return () => null;
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const rangeX = maxX - minX || 1;
  const rangeY = maxY - minY || 1;
  const range = Math.max(rangeX, rangeY);
  return (pos) => {
    if (!pos) return null;
    const px = ((pos.x - minX) / range) * (CANVAS - 40) + 20;
    // Flip Y so "north" on the map points up.
    const py = CANVAS - (((pos.y - minY) / range) * (CANVAS - 40) + 20);
    return [px, py];
  };
}
