// Timeline tab — horizontal axis per round with kill / grenade / bomb markers.
// Ticks are normalized to the round's own start/end window from the rounds
// payload; we approximate start_tick / end_tick by the first/last event in the
// round when round.duration_seconds isn't available.

import { useMemo } from "react";

const ROW_HEIGHT = 28;
const LEFT_LABEL_W = 60;
const RIGHT_PAD = 16;
const ROUND_WIDTH = 600;

export function Timeline({ match }) {
  const rounds = useMemo(() => buildRoundWindows(match), [match]);

  return (
    <div className="card scroll-x">
      <div style={{ minWidth: LEFT_LABEL_W + ROUND_WIDTH + RIGHT_PAD }}>
        {rounds.map((r) => (
          <RoundStrip key={r.round_number} round={r} />
        ))}
      </div>
    </div>
  );
}

function RoundStrip({ round }) {
  const span = Math.max(1, round.endTick - round.startTick);
  const ticksToX = (tick) =>
    LEFT_LABEL_W + ((tick - round.startTick) / span) * ROUND_WIDTH;

  return (
    <div style={{ position: "relative", height: ROW_HEIGHT, borderBottom: "1px solid var(--border)" }}>
      <span style={{
        position: "absolute", left: 0, top: 6, width: LEFT_LABEL_W - 8,
        color: "var(--text-dim)", fontSize: 12, textAlign: "right",
      }}>R{round.round_number}</span>

      <div style={{
        position: "absolute", left: LEFT_LABEL_W, top: ROW_HEIGHT / 2,
        height: 1, width: ROUND_WIDTH, background: "var(--border)",
      }} />

      {round.kills.map((k) => (
        <div key={`k${k.id}`}
             title={`tick ${k.tick} · ${k.weapon ?? ""}`}
             style={{
               position: "absolute", left: ticksToX(k.tick) - 3, top: ROW_HEIGHT / 2 - 4,
               width: 6, height: 8, background: "var(--loss)", borderRadius: 1,
             }} />
      ))}
      {round.grenades.map((g) => (
        <div key={`g${g.id}`}
             title={`${g.grenade_type} · tick ${g.tick_throw}`}
             style={{
               position: "absolute", left: ticksToX(g.tick_throw) - 2, top: ROW_HEIGHT / 2 - 2,
               width: 4, height: 4, background: grenadeColor(g.grenade_type), borderRadius: 4,
             }} />
      ))}
      {round.bombPlantTick != null && (
        <div title="bomb plant"
             style={{
               position: "absolute", left: ticksToX(round.bombPlantTick) - 5, top: ROW_HEIGHT / 2 - 7,
               width: 0, height: 0,
               borderLeft: "5px solid transparent", borderRight: "5px solid transparent",
               borderBottom: "10px solid var(--accent)",
             }} />
      )}
      {round.defuseTick != null && (
        <div title="defuse"
             style={{
               position: "absolute", left: ticksToX(round.defuseTick) - 4, top: ROW_HEIGHT / 2 - 5,
               width: 8, height: 10, background: "var(--win)", borderRadius: 2,
             }} />
      )}
    </div>
  );
}

function grenadeColor(t) {
  switch (t) {
    case "smoke":     return "var(--text-dim)";
    case "flashbang": return "rgba(255,250,180,0.9)";
    case "molotov":
    case "incendiary":return "rgba(220,120,40,0.9)";
    case "hegrenade": return "rgba(220,80,80,0.9)";
    case "decoy":     return "var(--text-faint)";
    default:          return "var(--text-faint)";
  }
}

function buildRoundWindows(match) {
  // The rounds payload doesn't have start/end ticks — derive from the events.
  // If a round has no events at all, fall back to a 1-tick span so the strip
  // still renders cleanly.
  return match.rounds.map((r) => {
    const kills = match.kills.filter((k) => k.round_number === r.round_number);
    const grenades = match.grenades.filter((g) => g.round_number === r.round_number);
    const allTicks = [
      ...kills.map((k) => k.tick),
      ...grenades.map((g) => g.tick_throw),
      r.bomb_plant_tick,
      r.defuse_tick,
    ].filter((t) => t != null);
    const startTick = allTicks.length ? Math.min(...allTicks) : 0;
    const endTick = allTicks.length ? Math.max(...allTicks) : 1;
    return {
      round_number: r.round_number,
      startTick,
      endTick,
      kills,
      grenades,
      bombPlantTick: r.bomb_plant_tick ?? null,
      defuseTick: r.defuse_tick ?? null,
    };
  });
}
