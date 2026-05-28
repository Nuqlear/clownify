// Nades tab — every thrown grenade, with the in-flight trajectory drawn on
// the radar and per-grenade damage / blind effects pulled from the backend.
//
// Filters: type chips + shared PlayerMultiSelect (thrower) + RoundFilter.
// Sort: click any header. Click a row to pin (multiple pins fan out on the
// radar); hover to preview without pinning.

import { useMemo, useState } from "react";
import { Card } from "../../components/ui/Card.jsx";
import { WeaponIcon } from "../../components/ui/WeaponIcon.jsx";
import { PlayerName } from "../../components/PlayerName.jsx";
import { NadeTypeFilter } from "../../components/NadeTypeFilter.jsx";
import { PlayerMultiSelect } from "../../components/PlayerMultiSelect.jsx";
import { RoundFilter } from "../../components/RoundFilter.jsx";
import { RadarZoomControls } from "../../components/RadarZoomControls.jsx";
import { useTickSnapshot } from "../../api/queries.js";
import { buildProjection, useMapData } from "../../lib/mapProjection.js";
import { useRadarZoom } from "../../lib/useRadarZoom.js";
import { buildRoundClocks, tickToClock } from "../../lib/weapons.js";
import { Fragment } from "react";
import { aliasTag, displayName } from "../../lib/format.js";
import { playerSideAt, sideSwitchRounds } from "../../lib/teams.js";
import { codecs, useQueryState } from "../../lib/useQueryState.js";
import { HalftimeRow } from "./Kills.jsx";
import { SortHeader, useSort } from "./_sort.jsx";

const CANVAS = 520;

// Players who died within this many ticks before the nade's detonation
// still render on the radar, marked as dead — they explain damage rows
// where the victim is no longer alive at the snapped tick. 3s at 64
// tickrate; matches SELF_FLASH_DEATH_WINDOW_TICKS server-side.
const RECENT_DEATH_GRACE_TICKS = 3 * 64;

const GRENADE_COLORS = {
  smoke:      { dot: "var(--fg-muted)",      track: "rgba(180,180,180,0.7)",       land: "rgba(180,180,180,0.35)" },
  flashbang:  { dot: "rgb(255,242,150)",     track: "rgba(255,242,150,0.85)",      land: "rgba(255,242,150,0.4)" },
  molotov:    { dot: "rgb(220,120,40)",      track: "rgba(220,120,40,0.85)",       land: "rgba(220,120,40,0.4)" },
  incendiary: { dot: "rgb(220,120,40)",      track: "rgba(220,120,40,0.85)",       land: "rgba(220,120,40,0.4)" },
  hegrenade:  { dot: "rgb(220,80,80)",       track: "rgba(220,80,80,0.85)",        land: "rgba(220,80,80,0.4)" },
  decoy:      { dot: "var(--fg-muted)",      track: "rgba(180,180,180,0.5)",       land: "rgba(180,180,180,0.2)" },
};

const TYPE_LABEL = {
  smoke: "smoke",
  flashbang: "flash",
  hegrenade: "HE",
  molotov: "molotov",
  incendiary: "incendiary",
  decoy: "decoy",
};

// Render order for the type filter when these grenades are present in the
// match. Anything not in this list (e.g. parser drift, unknown awpy types)
// is appended after.
const TYPE_ORDER = ["smoke", "flashbang", "hegrenade", "molotov", "incendiary", "decoy"];

const COLUMNS = [
  { key: "round_number", label: "R",         valueOf: (g) => g.round_number ?? 0 },
  { key: "tick_throw",   label: "time",      valueOf: (g) => g.tick_throw ?? 0 },
  { key: "thrower",      label: "thrower",   valueOf: (g, ctx) => {
      const p = ctx.players[g.thrower_steam_id];
      return p ? displayName(p).toLowerCase() : "";
    } },
  { key: "grenade_type", label: "type",      valueOf: (g) => g.grenade_type ?? "" },
  { key: "effect",       label: "effect",    valueOf: (g) => effectSortValue(g) },
];

function effectSortValue(g) {
  if (g.grenade_type === "flashbang") {
    return (g.enemies_flashed ?? 0) * 10 + (g.flash_duration_total ?? 0);
  }
  return g.damage_dealt ?? -1;
}

function detonationTick(g) {
  if (g.tick_detonate != null) return g.tick_detonate;
  const traj = g.trajectory ?? [];
  if (traj.length > 0) {
    const last = traj[traj.length - 1];
    if (typeof last?.tick === "number") return last.tick;
  }
  return (g.tick_throw ?? 0) + 96; // ~1.5s @ 64 tickrate
}

export function Nades({ match }) {
  const players = useMemo(
    () => Object.fromEntries(match.players.map((p) => [p.steam_id, p])),
    [match.players],
  );
  const clocks = useMemo(() => buildRoundClocks(match), [match]);
  const mapData = useMapData();

  const [pinned, setPinned] = useState(() => new Set());
  const [hover, setHover] = useState(null);
  const [filterType, setFilterType] = useQueryState("n_types", new Set(), codecs.csvSet);
  const [filterThrowers, setFilterThrowers] = useQueryState("n_throwers", [], codecs.csv);
  const [filterRounds, setFilterRounds] = useQueryState("n_rounds", [], codecs.csvNumbers);
  const radar = useRadarZoom({ canvas: CANVAS });
  // Inverse-zoom factor so UI markers (dots, text, stroke widths) stay
  // visually constant while smoke/molotov radii continue to scale with the
  // map (they represent real-world coverage).
  const inv = 1 / Math.max(1, radar.zoom * 0.6);

  const sort = useSort({ key: "round_number", direction: "asc", paramKey: "n_sort" });

  // Derive type filter options from grenades actually present in the match —
  // CS2 has CMolotovProjectile (→ "molotov") and CIncendiaryGrenade (which
  // the parser filters out because it carries no projectile track), so the
  // user shouldn't see an "incendiary" filter entry unless one actually
  // exists in the data.
  const availableTypes = useMemo(() => {
    const set = new Set();
    for (const g of match.grenades ?? []) set.add(g.grenade_type);
    const ordered = TYPE_ORDER.filter((t) => set.has(t));
    const extras = [...set].filter((t) => !TYPE_ORDER.includes(t));
    return [...ordered, ...extras.sort()];
  }, [match.grenades]);

  const throwers = useMemo(() => {
    const ids = new Set();
    for (const g of match.grenades ?? []) ids.add(g.thrower_steam_id);
    return (match.players ?? [])
      .filter((p) => ids.has(p.steam_id))
      .sort((a, b) => {
        if (a.is_friend !== b.is_friend) return a.is_friend ? -1 : 1;
        return displayName(a).localeCompare(displayName(b));
      });
  }, [match.grenades, match.players]);

  const rows = useMemo(() => {
    let r = match.grenades ?? [];
    if (filterType.size > 0)       r = r.filter((g) => filterType.has(g.grenade_type));
    if (filterThrowers.length > 0) r = r.filter((g) => filterThrowers.includes(g.thrower_steam_id));
    if (filterRounds.length > 0)   r = r.filter((g) => filterRounds.includes(g.round_number));
    return sort.apply(r, COLUMNS, { players });
  }, [match.grenades, filterType, filterThrowers, filterRounds, sort.key, sort.direction, players]);

  const fallbackPoints = useMemo(() => {
    const out = [];
    for (const g of rows) {
      if (g.throw_position) out.push(g.throw_position);
      if (g.land_position) out.push(g.land_position);
      for (const p of g.trajectory ?? []) out.push(p);
    }
    return out;
  }, [rows]);

  const { project, calibrated } = useMemo(
    () => buildProjection({ mapData, mapSlug: match.map, canvas: CANVAS, fallbackPoints }),
    [mapData, match.map, fallbackPoints],
  );

  const toggleSet = (set, value) => {
    const next = new Set(set);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    return next;
  };

  const swapRounds = useMemo(() => new Set(sideSwitchRounds(match.rounds ?? [])), [match.rounds]);
  const showDividers = sort.key === "round_number" && sort.direction === "asc";

  const visibleOnRadar = useMemo(() => {
    if (hover != null) return rows.filter((g) => g.id === hover);
    if (pinned.size > 0) return rows.filter((g) => pinned.has(g.id));
    return [];
  }, [rows, hover, pinned]);

  // When exactly one grenade is the focus (hovered or a single pin), fetch
  // the player snapshot at its detonation tick so we can render every
  // player's position when the nade landed. Useful for "did this flash
  // actually pop anyone".
  const focusGrenade = visibleOnRadar.length === 1 ? visibleOnRadar[0] : null;
  const focusTick = focusGrenade ? detonationTick(focusGrenade) : null;
  const { data: snapshot } = useTickSnapshot(
    focusGrenade ? match.match_id : null,
    focusTick,
  );

  // Walk the kills table to figure out who's dead at the nade's detonation,
  // and how long ago they died. Players within the grace window still
  // render — they're who took the damage on this nade row — but get a
  // dead-marker style so they aren't mistaken for live witnesses. Players
  // dead longer than the grace window are filtered out entirely.
  const deathInfoByPlayer = useMemo(() => {
    const map = new Map();  // steam_id (string) → death tick
    if (!focusGrenade || focusTick == null) return map;
    for (const k of match.kills ?? []) {
      if (k.round_number !== focusGrenade.round_number) continue;
      if (k.tick > focusTick) continue;
      const sid = String(k.victim_steam_id);
      const existing = map.get(sid);
      if (existing == null || k.tick > existing) map.set(sid, k.tick);
    }
    return map;
  }, [focusGrenade, focusTick, match.kills]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <UtilitySummary
        players={match.players}
        availableTypes={availableTypes}
        filterThrowers={filterThrowers}
      />
      <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) auto", gap: 16, alignItems: "flex-start" }}>
      <Card padded={false}>
        <div
          style={{
            padding: "12px 18px",
            borderBottom: "1px solid var(--border)",
            display: "flex",
            flexWrap: "wrap",
            gap: 10,
            alignItems: "center",
          }}
        >
          <PlayerMultiSelect
            players={throwers}
            selected={filterThrowers}
            onChange={setFilterThrowers}
            emptyLabel="all throwers"
            popoverHeader="throwers"
          />
          <RoundFilter
            rounds={match.rounds}
            selected={filterRounds}
            onChange={setFilterRounds}
          />
          <NadeTypeFilter
            options={availableTypes.map((t) => ({
              value: t,
              label: TYPE_LABEL[t] ?? t,
              color: GRENADE_COLORS[t]?.dot,
            }))}
            selected={filterType}
            onChange={setFilterType}
          />
          <div style={{ flex: 1 }} />
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
            }}
          >
            {rows.length} of {match.grenades?.length ?? 0}
          </span>
        </div>

        <div style={{ maxHeight: 560, overflowY: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead style={{ position: "sticky", top: 0, background: "var(--surface-1)", zIndex: 1 }}>
              <tr>
                {COLUMNS.map((c) => (
                  <SortHeader
                    key={c.key}
                    column={c}
                    sort={sort}
                    align={c.key === "round_number" || c.key === "tick_throw" ? "right" : "left"}
                  />
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={COLUMNS.length} style={{ padding: 24, color: "var(--fg-muted)", fontFamily: "var(--font-mono)", fontSize: 12 }}>
                    no grenades match these filters
                  </td>
                </tr>
              ) : rows.map((g, i) => {
                const isPinned = pinned.has(g.id);
                const prev = i > 0 ? rows[i - 1] : null;
                const crossedSwap = showDividers && prev && g.round_number !== prev.round_number && swapRounds.has(g.round_number);
                return (
                  <Fragment key={g.id}>
                    {crossedSwap && <HalftimeRow round={g.round_number} cols={COLUMNS.length} />}
                    <tr
                      onMouseEnter={() => setHover(g.id)}
                      onMouseLeave={() => setHover((h) => (h === g.id ? null : h))}
                      onClick={() => setPinned((s) => toggleSet(s, g.id))}
                      style={{
                        cursor: "pointer",
                        background: isPinned ? "color-mix(in oklab, var(--accent) 8%, transparent)" : undefined,
                      }}
                    >
                      <Td mono align="right">R{g.round_number}</Td>
                      <Td mono align="right">{tickToClock(g.tick_throw, g.round_number, clocks)}</Td>
                      <Td>
                        <PlayerName
                          player={players[g.thrower_steam_id]}
                          side={playerSideAt(players[g.thrower_steam_id]?.side_start, g.round_number)}
                        />
                      </Td>
                      <Td>
                        <span
                          title={TYPE_LABEL[g.grenade_type] ?? g.grenade_type}
                          style={{ color: GRENADE_COLORS[g.grenade_type]?.dot, display: "inline-flex", alignItems: "center" }}
                        >
                          <WeaponIcon weapon={g.grenade_type} size={22} title={TYPE_LABEL[g.grenade_type] ?? g.grenade_type} />
                        </span>
                      </Td>
                      <Td>
                        <EffectCell grenade={g} players={players} />
                      </Td>
                    </tr>
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <Card padded={false} style={{ width: CANVAS + 32 }}>
        <div
          style={{
            padding: "10px 16px",
            borderBottom: "1px solid var(--border)",
            display: "flex",
            gap: 10,
            alignItems: "center",
          }}
        >
          <span style={labelStyle}>radar · {match.map}</span>
          <span style={{ ...labelStyle, color: "var(--fg-muted)" }}>
            {hover != null
              ? "hover preview"
              : pinned.size > 0
                ? `${pinned.size} pinned`
                : "click a row to pin"}
          </span>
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
        <div
          ref={radar.containerRef}
          style={{
            position: "relative",
            width: CANVAS,
            height: CANVAS,
            margin: 16,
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
            style={{ position: "absolute", inset: 0, opacity: 0.7 }}
            onError={(e) => { e.currentTarget.style.display = "none"; }}
          />
          <svg
            width={CANVAS}
            height={CANVAS}
            style={{ position: "absolute", inset: 0 }}
          >
            {visibleOnRadar.map((g) => {
              const palette = GRENADE_COLORS[g.grenade_type] ?? GRENADE_COLORS.smoke;
              const traj = (g.trajectory ?? []).map((p) => project(p)).filter(Boolean);
              const throwPt = project(g.throw_position);
              const landPt = project(g.land_position);
              return (
                <g key={g.id}>
                  {traj.length >= 2 && (
                    <polyline
                      points={traj.map((p) => p.join(",")).join(" ")}
                      stroke={palette.track}
                      strokeWidth={1.5 * inv}
                      fill="none"
                      strokeDasharray={`${4 * inv},${3 * inv}`}
                    />
                  )}
                  {landPt && g.grenade_type === "smoke" && (
                    <circle cx={landPt[0]} cy={landPt[1]} r={28} fill={palette.land} stroke={palette.track} strokeOpacity={0.6} strokeWidth={inv} />
                  )}
                  {landPt && (g.grenade_type === "molotov" || g.grenade_type === "incendiary") && (
                    <circle cx={landPt[0]} cy={landPt[1]} r={18} fill={palette.land} />
                  )}
                  {throwPt && (
                    <circle cx={throwPt[0]} cy={throwPt[1]} r={4 * inv} fill="var(--positive)" stroke="rgba(0,0,0,0.5)" strokeWidth={inv} />
                  )}
                  {landPt && (
                    <circle cx={landPt[0]} cy={landPt[1]} r={4 * inv} fill={palette.dot} stroke="rgba(0,0,0,0.5)" strokeWidth={inv} />
                  )}
                </g>
              );
            })}
            {focusGrenade && snapshot && (snapshot.players ?? []).map((sp) => {
              const sid = String(sp.steam_id);
              const deathTick = deathInfoByPlayer.get(sid);
              // Filter out players who died longer ago than the grace window
              // — they're not relevant to this nade's effect. The snapshot
              // also carries an is_alive flag; trust the kills table only
              // (it has the precise tick), so we never drop a player who's
              // still genuinely alive due to a stale is_alive bit.
              const isDead = deathTick != null;
              if (isDead && focusTick - deathTick > RECENT_DEATH_GRACE_TICKS) {
                return null;
              }
              const playerMeta = players[sp.steam_id];
              const pt = project({ x: sp.x, y: sp.y });
              if (!pt) return null;
              const isThrower = sp.steam_id === focusGrenade.thrower_steam_id;
              // Per-round side, not match-start side — sides flip at
              // halftime/OT, so colouring by side_start paints post-swap
              // rounds with the wrong team colours.
              const side = playerSideAt(playerMeta?.side_start, focusGrenade.round_number);
              const liveColor = isThrower
                ? "var(--positive)"
                : side === "T"
                  ? "var(--orange-400)"
                  : side === "CT"
                    ? "var(--info)"
                    : "var(--fg-3)";
              const color = isDead ? "var(--fg-muted)" : liveColor;
              // Only draw the sight arm when we have a real yaw — matches
              // written before the parser captured ``yaw`` store 0, which
              // would make every dot face east. The dot alone is still
              // useful for "where was X standing when this nade landed".
              // Skip the yaw line for dead players — they're not looking
              // anywhere meaningful at this point.
              const hasYaw = !isDead && Number.isFinite(sp.yaw) && sp.yaw !== 0;
              const yawRad = hasYaw ? (sp.yaw * Math.PI) / 180 : 0;
              const dx = hasYaw ? Math.cos(yawRad) * 9 * inv : 0;
              const dy = hasYaw ? -Math.sin(yawRad) * 9 * inv : 0;
              const r = (isThrower ? 5 : 4) * inv;
              const name = playerMeta
                ? (aliasTag(playerMeta) ?? displayName(playerMeta))
                : sp.steam_id;
              return (
                <g key={`pp-${sp.steam_id}`} opacity={isDead ? 0.55 : 1}>
                  {hasYaw && (
                    <line
                      x1={pt[0]} y1={pt[1]}
                      x2={pt[0] + dx} y2={pt[1] + dy}
                      stroke={color}
                      strokeWidth={1.5 * inv}
                      opacity={0.8}
                    />
                  )}
                  <circle
                    cx={pt[0]} cy={pt[1]} r={r}
                    fill={color}
                    stroke="rgba(0,0,0,0.6)"
                    strokeWidth={inv}
                  >
                    <title>
                      {playerMeta ? displayName(playerMeta) : sp.steam_id}
                      {isThrower ? " (thrower)" : ""}
                      {isDead ? " (dead)" : ""}
                    </title>
                  </circle>
                  {/* Strike-through X for recently-dead players so they're
                      visually distinct from live witnesses on the radar. */}
                  {isDead && (
                    <>
                      <line
                        x1={pt[0] - r} y1={pt[1] - r}
                        x2={pt[0] + r} y2={pt[1] + r}
                        stroke="var(--negative)"
                        strokeWidth={1.5 * inv}
                      />
                      <line
                        x1={pt[0] - r} y1={pt[1] + r}
                        x2={pt[0] + r} y2={pt[1] - r}
                        stroke="var(--negative)"
                        strokeWidth={1.5 * inv}
                      />
                    </>
                  )}
                  <text
                    x={pt[0]} y={pt[1] - r - 4 * inv}
                    fill={isThrower ? "var(--fg-0)" : playerMeta?.is_friend ? "var(--fg-1)" : "var(--fg-2)"}
                    fontSize={(isThrower ? 11 : 10) * inv}
                    fontWeight={isThrower ? 700 : playerMeta?.is_friend ? 600 : 400}
                    textAnchor="middle"
                    fontFamily="var(--font-mono)"
                    paintOrder="stroke"
                    stroke="rgba(0,0,0,0.8)"
                    strokeWidth={2.5 * inv}
                    style={{ pointerEvents: "none" }}
                  >
                    {name}
                  </text>
                </g>
              );
            })}
          </svg>
          </div>
          {radar.isPanning && (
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
              auto-fit
            </div>
          )}
        </div>
        <div
          style={{
            padding: "8px 16px 14px",
            display: "flex",
            gap: 14,
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: "var(--fg-3)",
            flexWrap: "wrap",
          }}
        >
          <span><span style={{ color: "var(--positive)" }}>●</span> throw / thrower</span>
          <span><span style={{ color: "var(--fg-2)" }}>●</span> land</span>
          <span>– – trajectory</span>
          {focusGrenade && (
            <>
              <span><span style={{ color: "var(--orange-400)" }}>●</span> T at detonation</span>
              <span><span style={{ color: "var(--info)" }}>●</span> CT at detonation</span>
              <span><span style={{ color: "var(--negative)" }}>✕</span> killed within 3s</span>
            </>
          )}
        </div>
      </Card>
      </div>
    </div>
  );
}

// Per-player utility summary table — flash effectiveness + avg HE damage +
// nade counts by type. Stats come straight from MatchPlayerStatsRead so this
// is a frontend-only render with no extra fetches. We compute the averages
// (enemies-per-flash, blind-time-per-flash, HE-dmg-per-HE) here rather than
// adding them as denormalised fields server-side — it's pure division.
const UTIL_COLUMNS = [
  { key: "player",         label: "player",
    align: "left", sortable: true,
    valueOf: (p) => (p.is_friend ? 0 : 1) * 1e9 + (p.side_start === "CT" ? 1 : 0) * 1e6
              + (p.display_name ?? p.alias ?? "").toLowerCase().charCodeAt(0) },
  { key: "flash_assist",   label: "FA",        title: "flash assists this match",
    valueOf: (p) => p.flash_assist_count ?? 0 },
  { key: "enemies_flash",  label: "enemies/flash", title: "avg enemies popped per flash thrown",
    valueOf: (p) => avg(p.enemies_flashed, p.flashes_thrown) },
  { key: "team_flash",     label: "team/flash",    title: "avg teammates popped per flash thrown",
    valueOf: (p) => avg(p.teammates_flashed, p.flashes_thrown) },
  { key: "avg_blind",      label: "avg blind",     title: "avg blind seconds delivered per flash thrown",
    valueOf: (p) => avg(p.flash_duration_delivered_sec, p.flashes_thrown) },
  { key: "avg_he",         label: "avg HE dmg",    title: "avg HE damage per HE thrown",
    valueOf: (p) => avg(p.he_damage, p.he_thrown) },
  { key: "util_dmg",       label: "util dmg",      title: "total util damage (HE + molotov)",
    valueOf: (p) => p.util_damage_total ?? 0 },
  { key: "utility_total",  label: "utility thrown", title: "total utility thrown this match",
    align: "left",
    valueOf: (p) => (p.flashes_thrown ?? 0) + (p.smokes_thrown ?? 0) + (p.molotovs_thrown ?? 0) + (p.he_thrown ?? 0) },
];

function avg(num, denom) {
  if (!denom || denom <= 0) return -1;       // sortable: missing < any present value
  return (num ?? 0) / denom;
}

function UtilitySummary({ players, availableTypes, filterThrowers }) {
  // Default sort: by `player` valueOf which groups friends first, then by
  // side, then by name (squad always pinned at top).
  const sort = useSort({ key: "player", direction: "asc", paramKey: "util_sort" });

  const rows = useMemo(() => {
    let r = (players ?? []).filter((p) => {
      const total = (p.flashes_thrown ?? 0) + (p.smokes_thrown ?? 0)
                  + (p.molotovs_thrown ?? 0) + (p.he_thrown ?? 0);
      if (total === 0) return false;
      if (filterThrowers && filterThrowers.length > 0) {
        return filterThrowers.includes(p.steam_id);
      }
      return true;
    });
    return sort.apply(r, UTIL_COLUMNS);
  }, [players, filterThrowers, sort.key, sort.direction]);

  if (rows.length === 0) return null;

  return (
    <Card padded={false}>
      <div
        style={{
          padding: "12px 18px",
          borderBottom: "1px solid var(--border)",
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        utility summary{filterThrowers?.length ? ` · ${rows.length} of ${players.length}` : ""}
      </div>
      <div style={{ overflowX: "auto" }}>
        <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 760 }}>
          <thead>
            <tr>
              {UTIL_COLUMNS.map((c) => (
                <SortHeader
                  key={c.key}
                  column={c}
                  sort={sort}
                  align={c.align ?? "right"}
                />
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((p, i) => (
              <UtilityRow
                key={p.steam_id}
                player={p}
                availableTypes={availableTypes}
                last={i === rows.length - 1}
              />
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function UtilityRow({ player: p, availableTypes, last }) {
  const flashes = p.flashes_thrown ?? 0;
  const hes = p.he_thrown ?? 0;
  const enemiesPerFlash = flashes > 0 ? (p.enemies_flashed ?? 0) / flashes : null;
  const teamPerFlash    = flashes > 0 ? (p.teammates_flashed ?? 0) / flashes : null;
  const blindPerFlash   = flashes > 0 ? (p.flash_duration_delivered_sec ?? 0) / flashes : null;
  const heDmgAvg        = hes > 0 ? (p.he_damage ?? 0) / hes : null;
  const bb = last ? "none" : "1px solid var(--border)";

  const counts = {
    smoke:      p.smokes_thrown ?? 0,
    flashbang:  p.flashes_thrown ?? 0,
    hegrenade:  p.he_thrown ?? 0,
    molotov:    p.molotovs_thrown ?? 0,
  };

  return (
    <tr>
      <Sc bb={bb} align="left">
        <PlayerName player={p} side={p.side_start} />
      </Sc>
      <Sc bb={bb} mono>{p.flash_assist_count ?? 0}</Sc>
      <Sc bb={bb} mono>{enemiesPerFlash != null ? enemiesPerFlash.toFixed(2) : "—"}</Sc>
      <Sc bb={bb} mono color={teamPerFlash && teamPerFlash > 0.4 ? "var(--negative)" : "var(--fg-1)"}>
        {teamPerFlash != null ? teamPerFlash.toFixed(2) : "—"}
      </Sc>
      <Sc bb={bb} mono>{blindPerFlash != null ? `${blindPerFlash.toFixed(1)}s` : "—"}</Sc>
      <Sc bb={bb} mono>{heDmgAvg != null ? heDmgAvg.toFixed(0) : "—"}</Sc>
      <Sc bb={bb} mono>{p.util_damage_total ?? 0}</Sc>
      <Sc bb={bb} align="left">
        <NadeCounts counts={counts} availableTypes={availableTypes} />
      </Sc>
    </tr>
  );
}

function NadeCounts({ counts, availableTypes }) {
  // Only show entries for nade types this match actually has — otherwise we'd
  // get an empty "incendiary" slot for every player even when nobody threw one.
  const order = (availableTypes ?? []).filter((t) => (counts[t] ?? 0) > 0);
  if (order.length === 0) return <span style={{ color: "var(--fg-muted)", fontFamily: "var(--font-mono)", fontSize: 11 }}>—</span>;
  return (
    <span style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
      {order.map((t) => (
        <span
          key={t}
          title={`${counts[t]} ${TYPE_LABEL[t] ?? t}${counts[t] === 1 ? "" : "s"}`}
          style={{ display: "inline-flex", alignItems: "center", gap: 4, color: GRENADE_COLORS[t]?.dot }}
        >
          <WeaponIcon weapon={t} size={16} />
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-1)", fontVariantNumeric: "tabular-nums" }}>
            {counts[t]}
          </span>
        </span>
      ))}
    </span>
  );
}

function Sc({ children, bb, mono, align = "right", color = "var(--fg-1)" }) {
  return (
    <td
      style={{
        padding: "8px 12px",
        fontSize: mono ? 12 : 13,
        fontFamily: mono ? "var(--font-mono)" : "var(--font-sans)",
        fontVariantNumeric: mono ? "tabular-nums" : "normal",
        color,
        borderBottom: bb,
        textAlign: align,
        whiteSpace: "nowrap",
      }}
    >
      {children}
    </td>
  );
}

// Relation → name color. Enemies are the "good" outcome (accent), team and
// self are warnings (friendly fire / self-flash).
const RELATION_COLOR = {
  enemy: "var(--accent)",
  team: "var(--orange-400)",
  self: "var(--fg-muted)",
};

// Side comparison between thrower and victim at this round — molotov/HE damage
// rows don't carry an is_teammate flag, so derive friendly-fire client-side
// the same way the radar colours players.
function damageRelation(throwerId, victimId, players, round) {
  if (String(throwerId) === String(victimId)) return "self";
  const t = players[throwerId];
  const v = players[victimId];
  if (!t || !v) return "enemy";
  const ts = playerSideAt(t.side_start, round);
  const vs = playerSideAt(v.side_start, round);
  return ts && vs && ts === vs ? "team" : "enemy";
}

// Inline victim chip: nickname (relation-coloured) + a metric (blind seconds
// or damage). Falls back to the raw steam_id for non-roster players.
function VictimChip({ player, steamId, value, color }) {
  const name = player ? displayName(player) : steamId;
  return (
    <span style={{ display: "inline-flex", alignItems: "baseline", gap: 3 }}>
      <span style={{ color }}>{name}</span>
      {value != null && <span style={{ color: "var(--fg-3)" }}>{value}</span>}
    </span>
  );
}

const effectListStyle = {
  display: "inline-flex",
  flexWrap: "wrap",
  alignItems: "baseline",
  gap: "2px 10px",
  whiteSpace: "normal",
  maxWidth: 340,
  fontFamily: "var(--font-mono)",
  fontSize: 12,
};

function EffectCell({ grenade, players }) {
  const g = grenade;
  const round = g.round_number;
  if (g.grenade_type === "hegrenade" || g.grenade_type === "molotov" || g.grenade_type === "incendiary") {
    if (g.damage_dealt == null) return <Muted>—</Muted>;
    if (g.damage_dealt === 0) return <Muted>no damage</Muted>;
    const recipients = g.damage_recipients ?? [];
    return (
      <span style={effectListStyle}>
        <span style={{ color: "var(--negative)" }}>{g.damage_dealt} dmg</span>
        {recipients.map((r) => (
          <VictimChip
            key={r.steam_id}
            player={players[r.steam_id]}
            steamId={r.steam_id}
            value={r.damage}
            color={RELATION_COLOR[damageRelation(g.thrower_steam_id, r.steam_id, players, round)]}
          />
        ))}
      </span>
    );
  }
  if (g.grenade_type === "flashbang") {
    const flashed = g.flashed_players ?? [];
    if (flashed.length === 0) return <Muted>no effect</Muted>;
    return (
      <span style={effectListStyle}>
        {flashed.map((fp) => (
          <VictimChip
            key={fp.steam_id}
            player={players[fp.steam_id]}
            steamId={fp.steam_id}
            value={`${fp.blind_duration_seconds.toFixed(1)}s`}
            color={RELATION_COLOR[fp.relation] ?? "var(--fg-1)"}
          />
        ))}
      </span>
    );
  }
  if (g.grenade_type === "smoke" && g.land_position) {
    return <Muted>landed</Muted>;
  }
  return <Muted>—</Muted>;
}

function Muted({ children }) {
  return (
    <span style={{ color: "var(--fg-muted)", fontFamily: "var(--font-mono)", fontSize: 12 }}>
      {children}
    </span>
  );
}

const labelStyle = {
  fontFamily: "var(--font-mono)",
  fontSize: 11,
  color: "var(--fg-3)",
  textTransform: "uppercase",
  letterSpacing: "0.08em",
};

function Td({ mono, align = "left", children }) {
  return (
    <td
      style={{
        padding: "6px 12px",
        fontSize: 12,
        fontFamily: mono ? "var(--font-mono)" : "var(--font-sans)",
        fontVariantNumeric: mono ? "tabular-nums" : "normal",
        color: "var(--fg-1)",
        borderBottom: "1px solid var(--border)",
        whiteSpace: "nowrap",
        textAlign: align,
      }}
    >
      {children}
    </td>
  );
}
