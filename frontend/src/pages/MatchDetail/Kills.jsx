// Kills tab — every kill in the match. Header click sorts; click again
// flips direction. Filter by weapon category + headshots-only.

import { useMemo } from "react";
import { PlayerMultiSelect } from "../../components/PlayerMultiSelect.jsx";
import { PlayerName } from "../../components/PlayerName.jsx";
import { RoundFilter } from "../../components/RoundFilter.jsx";
import { TagIcon, WeaponIcon } from "../../components/ui/WeaponIcon.jsx";
import {
  buildRoundClocks,
  tickToClock,
  weaponMeta,
} from "../../lib/weapons.js";
import { displayName } from "../../lib/format.js";
import { playerSideAt, sideSwitchRounds } from "../../lib/teams.js";
import { codecs, useQueryState } from "../../lib/useQueryState.js";
import { SortHeader, useSort } from "./_sort.jsx";
import { Fragment } from "react";

const COLUMNS = [
  { key: "round_number", label: "R",       valueOf: (k) => k.round_number ?? 0 },
  { key: "tick",         label: "time",    valueOf: (k) => k.tick ?? 0 },
  { key: "killer",       label: "killer",  valueOf: (k, ctx) => playerLabel(ctx.players[k.killer_steam_id]) },
  { key: "victim",       label: "victim",  valueOf: (k, ctx) => playerLabel(ctx.players[k.victim_steam_id]) },
  { key: "weapon",       label: "weapon",  valueOf: (k) => weaponMeta(k.weapon).label.toLowerCase() },
  { key: "tags",         label: "tags",    sortable: false },
  { key: "damage_dealt", label: "dmg",     valueOf: (k) => k.damage_dealt ?? -1 },
  { key: "distance",     label: "dist",    valueOf: (k) => k.distance ?? 0 },
];

function playerLabel(p) {
  if (!p) return "";
  return displayName(p).toLowerCase();
}

export function Kills({ match }) {
  const [filterCategory, setFilterCategory] = useQueryState("k_cat", "");
  const [filterHsOnly, setFilterHsOnly] = useQueryState("k_hs", false, codecs.bool);
  const [filterPlayers, setFilterPlayers] = useQueryState("k_players", [], codecs.csv);
  const [filterRounds, setFilterRounds] = useQueryState("k_rounds", [], codecs.csvNumbers);

  const players = useMemo(
    () => Object.fromEntries(match.players.map((p) => [p.steam_id, p])),
    [match.players],
  );
  const clocks = useMemo(() => buildRoundClocks(match), [match]);
  const sort = useSort({ key: "round_number", direction: "asc", paramKey: "k_sort" });

  // Player picker options: every player who appears as either killer or
  // victim. Friends first, then by display name — same convention used by
  // PlayerMultiSelect on the other tabs.
  const pickablePlayers = useMemo(() => {
    const seen = new Set();
    for (const k of match.kills ?? []) {
      if (k.killer_steam_id) seen.add(k.killer_steam_id);
      if (k.victim_steam_id) seen.add(k.victim_steam_id);
    }
    return (match.players ?? [])
      .filter((p) => seen.has(p.steam_id))
      .sort((a, b) => {
        if (a.is_friend !== b.is_friend) return a.is_friend ? -1 : 1;
        return (a.display_name ?? a.alias ?? "").localeCompare(b.display_name ?? b.alias ?? "");
      });
  }, [match.kills, match.players]);

  const rows = useMemo(() => {
    let r = match.kills;
    if (filterCategory) r = r.filter((k) => weaponMeta(k.weapon).category === filterCategory);
    if (filterHsOnly)   r = r.filter((k) => k.headshot);
    if (filterPlayers.length > 0) {
      // Match if either side of the duel is in the picker — covers both
      // "show kills BY this player" and "show kills OF this player".
      const set = new Set(filterPlayers);
      r = r.filter((k) => set.has(k.killer_steam_id) || set.has(k.victim_steam_id));
    }
    if (filterRounds.length > 0) {
      const set = new Set(filterRounds);
      r = r.filter((k) => set.has(k.round_number));
    }
    return sort.apply(r, COLUMNS, { players });
  }, [match.kills, sort.key, sort.direction, filterCategory, filterHsOnly, filterPlayers, filterRounds, players]);

  const categories = useMemo(() => {
    const set = new Set();
    for (const k of match.kills) set.add(weaponMeta(k.weapon).category);
    return Array.from(set).sort();
  }, [match.kills]);

  // Halftime divider rows appear only when sorted by round ascending so
  // they preserve a meaningful "before/after halftime" visual split.
  const swapRounds = useMemo(() => new Set(sideSwitchRounds(match.rounds ?? [])), [match.rounds]);
  const showDividers = sort.key === "round_number" && sort.direction === "asc";

  return (
    <>
      <div className="card" style={{ marginBottom: 12 }}>
        <div className="row" style={{ flexWrap: "wrap", gap: 12, alignItems: "center" }}>
          <PlayerMultiSelect
            players={pickablePlayers}
            selected={filterPlayers}
            onChange={setFilterPlayers}
            emptyLabel="all players"
            popoverHeader="killer or victim"
          />
          <RoundFilter
            rounds={match.rounds}
            selected={filterRounds}
            onChange={setFilterRounds}
          />
          <label className="row-tight">
            <span className="tile-label" style={{ marginRight: 6 }}>category</span>
            <select value={filterCategory} onChange={(e) => setFilterCategory(e.target.value)}>
              <option value="">all</option>
              {categories.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
          <label className="row-tight">
            <input
              type="checkbox"
              checked={filterHsOnly}
              onChange={(e) => setFilterHsOnly(e.target.checked)}
            />
            <span>headshots only</span>
          </label>
          <div className="spacer" />
          <div className="muted" style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>
            {rows.length} kills
          </div>
        </div>
      </div>

      <div className="card scroll-x">
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <SortHeader
                  key={c.key}
                  column={c}
                  sort={sort}
                  align={["round_number", "tick", "distance", "damage_dealt"].includes(c.key) ? "right" : "left"}
                />
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((k, i) => {
              const killer = players[k.killer_steam_id];
              const victim = players[k.victim_steam_id];
              const killerSide = killer ? playerSideAt(killer.side_start, k.round_number) : null;
              const victimSide = victim ? playerSideAt(victim.side_start, k.round_number) : null;
              const prev = i > 0 ? rows[i - 1] : null;
              const crossedSwap = showDividers && prev && k.round_number !== prev.round_number && swapRounds.has(k.round_number);
              return (
              <Fragment key={k.id}>
              {crossedSwap && <HalftimeRow round={k.round_number} cols={COLUMNS.length} />}
              <tr>
                <td className="mono" style={{ textAlign: "right" }}>R{k.round_number}</td>
                <td className="mono" style={{ textAlign: "right" }}>{tickToClock(k.tick, k.round_number, clocks)}</td>
                <td>{killer ? <PlayerName player={killer} side={killerSide} /> : "world"}</td>
                <td><PlayerName player={victim} side={victimSide} /></td>
                <td>
                  <WeaponCell weapon={k.weapon} />
                </td>
                <td>
                  <KillTags kill={k} />
                </td>
                <td
                  className="mono"
                  style={{ textAlign: "right", color: k.damage_dealt != null ? "var(--fg-1)" : "var(--fg-muted)" }}
                  title={k.damage_dealt != null ? `${k.damage_dealt} damage by killer this round` : "no damage events recorded"}
                >
                  {k.damage_dealt != null ? k.damage_dealt : "—"}
                </td>
                <td className="mono" style={{ textAlign: "right" }}>{k.distance != null ? Math.round(k.distance) : "—"}</td>
              </tr>
              </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

function WeaponCell({ weapon }) {
  const meta = weaponMeta(weapon);
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        color: "var(--fg-1)",
      }}
      title={meta.label}
    >
      <WeaponIcon weapon={weapon} size={22} title={meta.label} />
    </span>
  );
}

function KillTags({ kill }) {
  const tags = [];
  if (kill.headshot)       tags.push({ icon: "headshot",   title: "headshot" });
  if (kill.wallbang)       tags.push({ icon: "penetrate",  title: "wallbang" });
  if (kill.through_smoke)  tags.push({ icon: "smoke_kill", title: "through smoke" });
  if (kill.no_scope)       tags.push({ icon: "noscope",    title: "no-scope" });
  if (tags.length === 0) return <span className="muted" style={{ fontFamily: "var(--font-mono)", fontSize: 11 }}>—</span>;
  return (
    <span style={{ display: "inline-flex", gap: 8, color: "var(--accent)" }}>
      {tags.map((t) => (
        <TagIcon key={t.icon} name={t.icon} size={16} title={t.title} />
      ))}
    </span>
  );
}

// Inserted between rows when crossing R12→R13, R24→R25, or any OT half
// boundary (only when the table is sorted by round ascending).
export function HalftimeRow({ round, cols }) {
  const label = round === 13
    ? "halftime"
    : round === 25
      ? "overtime"
      : "OT half";
  return (
    <tr>
      <td
        colSpan={cols}
        style={{
          padding: "8px 14px",
          background: "color-mix(in oklab, var(--accent) 8%, transparent)",
          borderTop: "1px dashed var(--accent)",
          borderBottom: "1px dashed var(--accent)",
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--accent)",
          textTransform: "uppercase",
          letterSpacing: "0.12em",
          textAlign: "center",
        }}
      >
        {label} · sides swap
      </td>
    </tr>
  );
}
