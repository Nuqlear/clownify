// Nades tab — flat grenade table. Selecting a row draws the trajectory on a
// small map preview at right. World coordinates render directly with a basic
// auto-scale to the visible bounding box; replace with the per-map transform
// constants when those land (see backend/app/static/maps/README.md).

import { useMemo, useState } from "react";
import { PlayerName } from "../../components/PlayerName.jsx";

export function Nades({ match }) {
  const [selected, setSelected] = useState(null);
  const players = Object.fromEntries(match.players.map((p) => [p.steam_id, p]));

  const selectedGrenade = useMemo(
    () => match.grenades.find((g) => g.id === selected) ?? null,
    [match.grenades, selected],
  );

  return (
    <div className="row" style={{ alignItems: "flex-start", gap: 16 }}>
      <div className="card" style={{ flex: 2 }}>
        <table>
          <thead>
            <tr>
              <th>R</th><th>Tick</th><th>Thrower</th><th>Type</th><th>Land x/y</th>
            </tr>
          </thead>
          <tbody>
            {match.grenades.map((g) => (
              <tr
                key={g.id}
                style={{ cursor: "pointer", background: g.id === selected ? "var(--bg-elev-2)" : undefined }}
                onClick={() => setSelected(g.id)}
              >
                <td className="mono">R{g.round_number}</td>
                <td className="mono">{g.tick_throw}</td>
                <td><PlayerName player={players[g.thrower_steam_id]} /></td>
                <td className="mono">{g.grenade_type}</td>
                <td className="mono muted">
                  {g.land_position
                    ? `${Math.round(g.land_position.x)}, ${Math.round(g.land_position.y)}`
                    : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card" style={{ flex: 1, minWidth: 260 }}>
        <h3>Trajectory preview</h3>
        {selectedGrenade ? (
          <TrajectoryPreview grenade={selectedGrenade} mapName={match.map} />
        ) : (
          <div className="muted">Pick a row to preview.</div>
        )}
      </div>
    </div>
  );
}

function TrajectoryPreview({ grenade, mapName }) {
  const points = grenade.trajectory ?? [];
  if (!points.length && !grenade.throw_position) {
    return <div className="muted">No trajectory data.</div>;
  }

  // Auto-fit the visible points into a 240×240 SVG box. This is honest about
  // not having per-map world↔radar transforms yet — see Map tab + the
  // radar README in the backend.
  const xs = points.map((p) => p.x).concat(grenade.throw_position ? [grenade.throw_position.x] : []);
  const ys = points.map((p) => p.y).concat(grenade.throw_position ? [grenade.throw_position.y] : []);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const rangeX = maxX - minX || 1;
  const rangeY = maxY - minY || 1;
  const range = Math.max(rangeX, rangeY);
  const project = (x, y) => [
    ((x - minX) / range) * 220 + 10,
    220 - ((y - minY) / range) * 220 + 10,
  ];

  const path = points.length
    ? "M " + points.map((p) => project(p.x, p.y).join(",")).join(" L ")
    : "";

  return (
    <>
      <svg width={240} height={240} style={{ background: "var(--bg-elev-2)", borderRadius: 4 }}>
        {path && <path d={path} stroke="var(--accent)" strokeWidth={1.5} fill="none" />}
        {grenade.throw_position && (() => {
          const [x, y] = project(grenade.throw_position.x, grenade.throw_position.y);
          return <circle cx={x} cy={y} r={4} fill="var(--win)" />;
        })()}
        {grenade.land_position && (() => {
          const [x, y] = project(grenade.land_position.x, grenade.land_position.y);
          return <circle cx={x} cy={y} r={4} fill="var(--loss)" />;
        })()}
      </svg>
      <div className="muted" style={{ marginTop: 8, fontSize: 12 }}>
        <span style={{ color: "var(--win)" }}>●</span> throw{" "}
        <span style={{ color: "var(--loss)" }}>●</span> land · world coords on {mapName}
      </div>
    </>
  );
}
