// Rounds tab — one row per round; expand to see the kills/grenades for that round.

import { useState } from "react";
import { prettyHighlightType } from "../../components/MatchCard.jsx";
import { PlayerName } from "../../components/PlayerName.jsx";

export function Rounds({ match }) {
  const [openRound, setOpenRound] = useState(null);
  const players = Object.fromEntries(match.players.map((p) => [p.steam_id, p]));
  const killsByRound = groupBy(match.kills, "round_number");
  const grenadesByRound = groupBy(match.grenades, "round_number");
  const highlightsByRound = groupBy(match.highlights, "round_number");

  return (
    <div className="card scroll-x">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Winner</th>
            <th>Win type</th>
            <th>Duration</th>
            <th>MVP</th>
            <th>Plant</th>
            <th>Defuse</th>
            <th>Damage T/CT</th>
            <th>Eq T/CT</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {match.rounds.map((r) => {
            const isOpen = openRound === r.round_number;
            return (
              <RoundRow
                key={r.round_number}
                round={r}
                open={isOpen}
                onToggle={() => setOpenRound(isOpen ? null : r.round_number)}
                players={players}
                kills={killsByRound[r.round_number] ?? []}
                grenades={grenadesByRound[r.round_number] ?? []}
                highlights={highlightsByRound[r.round_number] ?? []}
              />
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function RoundRow({ round, open, onToggle, players, kills, grenades, highlights }) {
  return (
    <>
      <tr style={{ cursor: "pointer" }} onClick={onToggle}>
        <td className="mono">{open ? "▼" : "▶"} R{round.round_number}</td>
        <td className={round.winner_side === "T" ? "side-t" : "side-ct"}>
          {round.winner_side ?? "—"}
        </td>
        <td className="muted">{round.win_type ?? "—"}</td>
        <td className="mono">{round.duration_seconds ? `${Math.round(round.duration_seconds)}s` : "—"}</td>
        <td>{round.mvp_steam_id ? <PlayerName player={players[round.mvp_steam_id]} /> : "—"}</td>
        <td>{round.bomb_plant_tick ? "yes" : ""}</td>
        <td>{round.defuse_tick ? "yes" : ""}</td>
        <td className="mono muted">{round.damage_t ?? 0}/{round.damage_ct ?? 0}</td>
        <td className="mono muted">${round.equipment_value_t ?? 0}/${round.equipment_value_ct ?? 0}</td>
        <td>
          {highlights.length > 0 && (
            <span className="badge accent">{prettyHighlightType(highlights[0].type)}</span>
          )}
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={10} style={{ background: "var(--bg-elev-2)" }}>
            <div className="row" style={{ alignItems: "flex-start", gap: 32 }}>
              <RoundKills kills={kills} players={players} />
              <RoundGrenades grenades={grenades} players={players} />
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

function RoundKills({ kills, players }) {
  if (kills.length === 0) return <div className="muted">No kills.</div>;
  return (
    <div>
      <h3>Kills</h3>
      <table style={{ minWidth: 360 }}>
        <thead>
          <tr><th>Tick</th><th>Killer</th><th>Victim</th><th>Weapon</th></tr>
        </thead>
        <tbody>
          {kills.map((k) => (
            <tr key={k.id}>
              <td className="mono">{k.tick}</td>
              <td>{k.killer_steam_id ? <PlayerName player={players[k.killer_steam_id]} /> : "world"}</td>
              <td><PlayerName player={players[k.victim_steam_id]} /></td>
              <td className="mono">{k.weapon ?? "—"}{k.headshot ? " HS" : ""}{k.wallbang ? " WB" : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RoundGrenades({ grenades, players }) {
  if (grenades.length === 0) return <div className="muted">No grenades.</div>;
  return (
    <div>
      <h3>Grenades</h3>
      <table style={{ minWidth: 280 }}>
        <thead>
          <tr><th>Tick</th><th>Thrower</th><th>Type</th></tr>
        </thead>
        <tbody>
          {grenades.map((g) => (
            <tr key={g.id}>
              <td className="mono">{g.tick_throw}</td>
              <td><PlayerName player={players[g.thrower_steam_id]} /></td>
              <td className="mono">{g.grenade_type}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function groupBy(items, key) {
  const out = {};
  for (const it of items) (out[it[key]] ??= []).push(it);
  return out;
}
