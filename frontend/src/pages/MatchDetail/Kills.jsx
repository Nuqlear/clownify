// Kills tab — flat sortable, filterable table of every kill in the match.

import { useMemo, useState } from "react";
import { PlayerName } from "../../components/PlayerName.jsx";

const COLUMNS = [
  { key: "round_number", label: "R" },
  { key: "tick",         label: "Tick" },
  { key: "killer",       label: "Killer", sortKey: "killer_steam_id" },
  { key: "victim",       label: "Victim", sortKey: "victim_steam_id" },
  { key: "weapon",       label: "Weapon" },
  { key: "headshot",     label: "HS" },
  { key: "wallbang",     label: "WB" },
  { key: "through_smoke",label: "Smoke" },
  { key: "distance",     label: "Dist" },
];

export function Kills({ match }) {
  const [sortKey, setSortKey] = useState("round_number");
  const [sortAsc, setSortAsc] = useState(true);
  const [filterWeapon, setFilterWeapon] = useState("");
  const [filterHsOnly, setFilterHsOnly] = useState(false);

  const players = Object.fromEntries(match.players.map((p) => [p.steam_id, p]));

  const rows = useMemo(() => {
    let r = match.kills;
    if (filterWeapon) r = r.filter((k) => k.weapon === filterWeapon);
    if (filterHsOnly) r = r.filter((k) => k.headshot);
    const sk = COLUMNS.find((c) => c.key === sortKey)?.sortKey ?? sortKey;
    r = [...r].sort((a, b) => compare(a[sk], b[sk]) * (sortAsc ? 1 : -1));
    return r;
  }, [match.kills, sortKey, sortAsc, filterWeapon, filterHsOnly]);

  const weapons = useMemo(() => {
    return Array.from(new Set(match.kills.map((k) => k.weapon).filter(Boolean))).sort();
  }, [match.kills]);

  return (
    <>
      <div className="card">
        <div className="row">
          <label>
            <span className="tile-label">Weapon</span>{" "}
            <select value={filterWeapon} onChange={(e) => setFilterWeapon(e.target.value)}>
              <option value="">All</option>
              {weapons.map((w) => <option key={w} value={w}>{w}</option>)}
            </select>
          </label>
          <label className="row-tight" style={{ marginLeft: 12 }}>
            <input type="checkbox" checked={filterHsOnly} onChange={(e) => setFilterHsOnly(e.target.checked)} />
            <span>Headshots only</span>
          </label>
          <div className="spacer" />
          <div className="muted">{rows.length} kills</div>
        </div>
      </div>

      <div className="card scroll-x">
        <table>
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <th
                  key={c.key}
                  className="sortable"
                  onClick={() => {
                    if (sortKey === c.key) setSortAsc((v) => !v);
                    else { setSortKey(c.key); setSortAsc(true); }
                  }}
                >
                  {c.label}{sortKey === c.key ? (sortAsc ? " ▲" : " ▼") : ""}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((k) => (
              <tr key={k.id}>
                <td className="mono">R{k.round_number}</td>
                <td className="mono">{k.tick}</td>
                <td>{k.killer_steam_id ? <PlayerName player={players[k.killer_steam_id]} /> : "world"}</td>
                <td><PlayerName player={players[k.victim_steam_id]} /></td>
                <td className="mono">{k.weapon ?? "—"}</td>
                <td>{k.headshot ? "✓" : ""}</td>
                <td>{k.wallbang ? "✓" : ""}</td>
                <td>{k.through_smoke ? "✓" : ""}</td>
                <td className="mono">{k.distance != null ? Math.round(k.distance) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function compare(a, b) {
  if (a == null && b == null) return 0;
  if (a == null) return -1;
  if (b == null) return 1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b));
}
