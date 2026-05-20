// Combined Rounds + Timeline tab.
//
// Per-round strip layout:
//   ┌─ R# · winner side · win-type icon · MVP · damage T/CT · eq T/CT  ─┐
//   │  [timeline axis with kill/grenade/plant/defuse markers]            │
//   └──────────── click to expand kill & grenade details ────────────────┘
//
// The old standalone Timeline tab is now folded into each round strip. Win
// types and grenade types are rendered as icons; weapon names use the
// weapon catalog from lib/weapons.js. Time within a round is displayed as
// mm:ss using buildRoundClocks.

import { Fragment, useMemo, useState } from "react";
import { PlayerName } from "../../components/PlayerName.jsx";
import { Card } from "../../components/ui/Card.jsx";
import { Chip } from "../../components/ui/Chip.jsx";
import { Icon } from "../../components/ui/Icon.jsx";
import { TagIcon, WeaponIcon } from "../../components/ui/WeaponIcon.jsx";
import { fmtDuration } from "../../lib/format.js";
import {
  buildRoundClocks,
  TICK_RATE,
  tickToClock,
  weaponMeta,
} from "../../lib/weapons.js";
import { playerSideAt, sideSwitchRounds } from "../../lib/teams.js";
import { prettyHighlightType } from "../../components/MatchCard.jsx";

const ROUND_WIDTH = 760;
const AXIS_HEIGHT = 44;
const TIMELINE_ICON = 14;

const WIN_TYPE_ICONS = {
  bomb:   { icon: "bolt",   tint: "var(--accent)",    label: "bomb" },
  defuse: { icon: "swords", tint: "var(--info)",      label: "defuse" },
  elim:   { icon: "crosshair", tint: "var(--negative)", label: "elimination" },
  time:   { icon: "calendar",  tint: "var(--fg-3)",   label: "time" },
};

const GRENADE_COLORS = {
  smoke:      "var(--fg-muted)",
  flashbang:  "rgba(255,250,180,0.95)",
  molotov:    "rgba(220,120,40,0.95)",
  incendiary: "rgba(220,120,40,0.95)",
  hegrenade:  "rgba(220,80,80,0.95)",
  decoy:      "var(--fg-muted)",
};

export function Rounds({ match }) {
  const [openRound, setOpenRound] = useState(null);
  const players = useMemo(
    () => Object.fromEntries(match.players.map((p) => [p.steam_id, p])),
    [match.players],
  );
  const clocks = useMemo(() => buildRoundClocks(match), [match]);

  const killsByRound = useMemo(() => groupBy(match.kills, "round_number"), [match.kills]);
  const grenadesByRound = useMemo(() => groupBy(match.grenades, "round_number"), [match.grenades]);
  const highlightsByRound = useMemo(() => groupBy(match.highlights, "round_number"), [match.highlights]);
  const damagesByRound = useMemo(() => groupBy(match.round_damages ?? [], "round_number"), [match.round_damages]);
  const swapRounds = useMemo(() => new Set(sideSwitchRounds(match.rounds ?? [])), [match.rounds]);

  // Round window: prefer round.duration_seconds * tickrate; fall back to
  // (max_event_tick - start). The start is whatever clocks.get(rn) returns
  // (min observed tick for the round).
  const windowFor = (round) => {
    const start = clocks.get(round.round_number);
    if (start == null) return { start: 0, end: 1 };
    const fromDuration = round.duration_seconds
      ? Math.round(round.duration_seconds * TICK_RATE)
      : null;
    const kills = killsByRound[round.round_number] ?? [];
    const grenades = grenadesByRound[round.round_number] ?? [];
    const allTicks = [
      ...kills.map((k) => k.tick),
      ...grenades.map((g) => g.tick_throw),
      round.bomb_plant_tick,
      round.defuse_tick,
    ].filter(Number.isFinite);
    const fromEvents = allTicks.length ? Math.max(...allTicks) - start : 0;
    const span = Math.max(fromDuration ?? 0, fromEvents, 1);
    return { start, end: start + span };
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <Card padded={false}>
        <div
          style={{
            padding: "12px 18px",
            borderBottom: "1px solid var(--border)",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 16,
          }}
        >
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
            }}
          >
            {match.rounds.length} rounds · click a row to expand
          </span>
          <Legend />
        </div>
        <div style={{ overflowX: "auto" }}>
          {match.rounds.map((r, idx) => {
            const isOpen = openRound === r.round_number;
            const window = windowFor(r);
            const showSwap = idx > 0 && swapRounds.has(r.round_number);
            const switchLabel = showSwap
              ? (r.round_number === 13 ? "halftime · sides swap" : "OT half · sides swap")
              : null;
            return (
              <Fragment key={r.round_number}>
                {switchLabel && <SidesSwitchRow label={switchLabel} />}
                <RoundStrip
                  round={r}
                  open={isOpen}
                  onToggle={() => setOpenRound(isOpen ? null : r.round_number)}
                  window={window}
                  kills={killsByRound[r.round_number] ?? []}
                  grenades={grenadesByRound[r.round_number] ?? []}
                  highlights={highlightsByRound[r.round_number] ?? []}
                  players={players}
                />
                {isOpen && (
                  <RoundDetail
                    round={r}
                    kills={killsByRound[r.round_number] ?? []}
                    grenades={grenadesByRound[r.round_number] ?? []}
                    damages={damagesByRound[r.round_number] ?? []}
                    clocks={clocks}
                    players={players}
                  />
                )}
              </Fragment>
            );
          })}
        </div>
      </Card>
    </div>
  );
}

function RoundStrip({ round, open, onToggle, window, kills, grenades, highlights, players }) {
  const span = Math.max(1, window.end - window.start);
  const xFor = (tick) => Math.max(0, Math.min(ROUND_WIDTH, ((tick - window.start) / span) * ROUND_WIDTH));
  const winType = WIN_TYPE_ICONS[round.win_type ?? ""] ?? null;
  const sideColor = round.winner_side === "T" ? "var(--orange-400)" : round.winner_side === "CT" ? "var(--info)" : "var(--fg-3)";

  return (
    <button
      type="button"
      onClick={onToggle}
      style={{
        display: "grid",
        gridTemplateColumns: "80px 1fr auto",
        gap: 16,
        width: "100%",
        minWidth: ROUND_WIDTH + 240,
        padding: "10px 18px",
        background: open ? "var(--surface-2)" : "transparent",
        border: "none",
        borderBottom: "1px solid var(--border)",
        cursor: "pointer",
        textAlign: "left",
        alignItems: "center",
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            fontWeight: 600,
            color: "var(--fg-0)",
            fontVariantNumeric: "tabular-nums",
          }}
        >
          R{round.round_number}
        </span>
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: sideColor,
            textTransform: "uppercase",
            letterSpacing: "0.08em",
          }}
        >
          {round.winner_side ?? "—"} win
        </span>
      </div>

      <div style={{ position: "relative", height: AXIS_HEIGHT, width: ROUND_WIDTH }}>
        <div
          style={{
            position: "absolute",
            top: AXIS_HEIGHT / 2,
            left: 0, right: 0,
            height: 1,
            background: "var(--border)",
          }}
        />
        {kills.map((k) => {
          const x = xFor(k.tick);
          const tone = k.headshot ? "var(--accent)" : "var(--fg-1)";
          return (
            <div
              key={`k${k.id}`}
              title={`${weaponMeta(k.weapon).label}${k.headshot ? " · HS" : ""}`}
              style={{
                position: "absolute",
                left: x - TIMELINE_ICON,
                top: AXIS_HEIGHT / 2 - TIMELINE_ICON / 2,
                color: tone,
                display: "flex",
                alignItems: "center",
                gap: 2,
              }}
            >
              <WeaponIcon weapon={k.weapon} size={TIMELINE_ICON} />
              {k.headshot && <TagIcon name="headshot" size={TIMELINE_ICON - 2} />}
            </div>
          );
        })}
        {grenades.map((g) => {
          const x = xFor(g.tick_throw);
          const c = GRENADE_COLORS[g.grenade_type] ?? "var(--fg-muted)";
          return (
            <div
              key={`g${g.id}`}
              title={`${g.grenade_type} · tick ${g.tick_throw}`}
              style={{
                position: "absolute",
                left: x - TIMELINE_ICON / 2,
                top: AXIS_HEIGHT / 2 + 6,
                color: c,
                display: "flex",
                alignItems: "center",
              }}
            >
              <WeaponIcon weapon={g.grenade_type} size={TIMELINE_ICON - 2} />
            </div>
          );
        })}
        {round.bomb_plant_tick != null && (
          <div
            title="bomb plant"
            style={{
              position: "absolute",
              left: xFor(round.bomb_plant_tick) - 8,
              top: AXIS_HEIGHT / 2 - 14,
              width: 0,
              height: 0,
              borderLeft: "8px solid transparent",
              borderRight: "8px solid transparent",
              borderBottom: "14px solid var(--accent)",
            }}
          />
        )}
        {round.defuse_tick != null && (
          <div
            title="defuse"
            style={{
              position: "absolute",
              left: xFor(round.defuse_tick) - 6,
              top: AXIS_HEIGHT / 2 - 8,
              width: 12,
              height: 14,
              background: "var(--info)",
              borderRadius: 2,
            }}
          />
        )}
      </div>

      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 14,
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-2)",
          whiteSpace: "nowrap",
        }}
      >
        {winType ? (
          <span
            title={`win: ${winType.label}`}
            style={{ display: "inline-flex", alignItems: "center", gap: 4, color: winType.tint }}
          >
            <Icon name={winType.icon} size={12} />
            {winType.label}
          </span>
        ) : (
          <span style={{ color: "var(--fg-muted)" }}>—</span>
        )}
        {round.mvp_steam_id && (
          <span
            title={`mvp: ${players[round.mvp_steam_id]?.display_name ?? "?"}`}
            style={{ display: "inline-flex", alignItems: "center", gap: 4 }}
          >
            <Icon name="trophy" size={12} style={{ color: "var(--accent)" }} />
            {players[round.mvp_steam_id]?.display_name?.slice(0, 12) ?? "?"}
          </span>
        )}
        <span title="round duration">
          {round.duration_seconds ? fmtDuration(round.duration_seconds) : "—"}
        </span>
        <span title="damage T / CT">
          <span style={{ color: "var(--orange-400)" }}>{round.damage_t ?? 0}</span>
          {" / "}
          <span style={{ color: "var(--info)" }}>{round.damage_ct ?? 0}</span>
        </span>
        {highlights.length > 0 && (
          <Chip tone="accent">{prettyHighlightType(highlights[0].type)}</Chip>
        )}
        <Icon
          name="chevronD"
          size={12}
          style={{
            color: "var(--fg-3)",
            transition: "transform var(--dur-fast) var(--ease-out)",
            transform: open ? "rotate(180deg)" : "rotate(0)",
          }}
        />
      </div>
    </button>
  );
}

function RoundDetail({ round, kills, grenades, damages, clocks, players }) {
  return (
    <div
      style={{
        padding: "16px 18px",
        background: "var(--surface-2)",
        borderBottom: "1px solid var(--border)",
        display: "grid",
        gap: 24,
        gridTemplateColumns: "1fr 1fr 0.85fr",
      }}
    >
      <div>
        <SectionHeader>kills · {kills.length}</SectionHeader>
        {kills.length === 0 ? (
          <Empty>no kills this round</Empty>
        ) : (
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <Th>time</Th>
                <Th>killer</Th>
                <Th>victim</Th>
                <Th>weapon</Th>
                <Th>tags</Th>
              </tr>
            </thead>
            <tbody>
              {kills.map((k, i) => {
                const killer = players[k.killer_steam_id];
                const victim = players[k.victim_steam_id];
                return (
                <tr key={k.id}>
                  <Td mono>{tickToClock(k.tick, k.round_number, clocks)}</Td>
                  <Td>
                    {killer
                      ? <PlayerName player={killer} side={playerSideAt(killer.side_start, k.round_number)} />
                      : "world"}
                  </Td>
                  <Td>
                    <PlayerName
                      player={victim}
                      side={victim ? playerSideAt(victim.side_start, k.round_number) : null}
                    />
                  </Td>
                  <Td>
                    <span title={weaponMeta(k.weapon).label} style={{ display: "inline-flex", alignItems: "center" }}>
                      <WeaponIcon weapon={k.weapon} size={20} title={weaponMeta(k.weapon).label} />
                    </span>
                  </Td>
                  <Td>
                    <KillTags kill={k} />
                  </Td>
                </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      <div>
        <SectionHeader>damage</SectionHeader>
        {damages.length === 0 ? (
          <Empty>no damage events recorded</Empty>
        ) : (
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <Th>player</Th>
                <Th>dmg</Th>
                <Th>K</Th>
              </tr>
            </thead>
            <tbody>
              {damages.map((d) => {
                const p = players[d.steam_id];
                return (
                  <tr key={d.steam_id}>
                    <Td>
                      {p
                        ? <PlayerName player={p} side={playerSideAt(p.side_start, round.round_number)} />
                        : d.steam_id}
                    </Td>
                    <Td mono>{d.damage}</Td>
                    <Td mono>{d.kills}</Td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      <div>
        <SectionHeader>grenades · {grenades.length}</SectionHeader>
        {grenades.length === 0 ? (
          <Empty>no grenades this round</Empty>
        ) : (
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <Th>time</Th>
                <Th>thrower</Th>
                <Th>type</Th>
              </tr>
            </thead>
            <tbody>
              {grenades.map((g) => (
                <tr key={g.id}>
                  <Td mono>{tickToClock(g.tick_throw, g.round_number, clocks)}</Td>
                  <Td>
                    <PlayerName
                      player={players[g.thrower_steam_id]}
                      side={playerSideAt(players[g.thrower_steam_id]?.side_start, g.round_number)}
                    />
                  </Td>
                  <Td>
                    <span
                      title={g.grenade_type}
                      style={{
                        display: "inline-flex",
                        alignItems: "center",
                        color: GRENADE_COLORS[g.grenade_type] ?? "var(--fg-muted)",
                      }}
                    >
                      <WeaponIcon weapon={g.grenade_type} size={20} title={g.grenade_type} />
                    </span>
                  </Td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function KillTags({ kill }) {
  const tags = [];
  if (kill.headshot)      tags.push({ icon: "headshot",   title: "headshot" });
  if (kill.wallbang)      tags.push({ icon: "penetrate",  title: "wallbang" });
  if (kill.through_smoke) tags.push({ icon: "smoke_kill", title: "through smoke" });
  if (kill.no_scope)      tags.push({ icon: "noscope",    title: "no-scope" });
  if (tags.length === 0) return <span style={{ color: "var(--fg-muted)", fontFamily: "var(--font-mono)", fontSize: 10 }}>—</span>;
  return (
    <span style={{ display: "inline-flex", gap: 6, color: "var(--accent)" }}>
      {tags.map((t) => (
        <TagIcon key={t.icon} name={t.icon} size={14} title={t.title} />
      ))}
    </span>
  );
}

function Legend() {
  const cell = { display: "inline-flex", alignItems: "center", gap: 4 };
  return (
    <div style={{ display: "flex", gap: 12, fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
      <span style={cell}><span style={{ color: "var(--fg-1)", display: "inline-flex" }}><WeaponIcon weapon="ak47" size={10} /></span> kill</span>
      <span style={cell}><span style={{ color: "var(--accent)", display: "inline-flex" }}><TagIcon name="headshot" size={10} /></span> headshot</span>
      <span style={cell}><span style={{ color: "var(--accent)" }}>▲</span> plant</span>
      <span style={cell}><span style={{ color: "var(--info)" }}>▮</span> defuse</span>
    </div>
  );
}

function SectionHeader({ children }) {
  return (
    <div
      style={{
        fontFamily: "var(--font-mono)",
        fontSize: 10,
        color: "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
        marginBottom: 8,
      }}
    >
      {children}
    </div>
  );
}

function Th({ children }) {
  return (
    <th
      style={{
        textAlign: "left",
        padding: "4px 8px",
        fontFamily: "var(--font-mono)",
        fontSize: 9,
        color: "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
        fontWeight: 500,
        borderBottom: "1px solid var(--border)",
      }}
    >
      {children}
    </th>
  );
}

function Td({ mono, children }) {
  return (
    <td
      style={{
        padding: "5px 8px",
        fontSize: 12,
        fontFamily: mono ? "var(--font-mono)" : "var(--font-sans)",
        fontVariantNumeric: mono ? "tabular-nums" : "normal",
        color: "var(--fg-1)",
      }}
    >
      {children}
    </td>
  );
}

function Empty({ children }) {
  return (
    <div style={{ padding: "8px 0", color: "var(--fg-muted)", fontFamily: "var(--font-mono)", fontSize: 11 }}>
      {children}
    </div>
  );
}

function groupBy(items, key) {
  const out = {};
  for (const it of items) (out[it[key]] ??= []).push(it);
  return out;
}

function SidesSwitchRow({ label }) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 12,
        padding: "10px 18px",
        background: "color-mix(in oklab, var(--accent) 6%, transparent)",
        borderBottom: "1px solid var(--border)",
        borderTop: "1px solid var(--border)",
      }}
    >
      <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--accent)",
          textTransform: "uppercase",
          letterSpacing: "0.12em",
          display: "inline-flex",
          alignItems: "center",
          gap: 8,
        }}
      >
        <span style={{ color: "var(--orange-400)" }}>T</span>
        <Icon name="refresh" size={11} />
        <span style={{ color: "var(--info)" }}>CT</span>
        <span style={{ color: "var(--fg-3)", marginLeft: 4 }}>{label}</span>
      </div>
      <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
    </div>
  );
}
