// Player profile — hero + time-window pills + aggregate stat strip +
// rating trend chart + per-map breakdown + recent matches + synergy +
// recent highlights.
//
// Mirrors the design kit's Player.jsx but consumes the real API shape
// (key_stats / trend / map_breakdown / synergy / recent_matches /
// recent_highlights) instead of the mockup's mock data.

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Area,
  AreaChart,
} from "recharts";

import { useCurrentUser, usePlayerProfile } from "../api/queries.js";
import { DateRangePicker } from "../components/DateRangePicker.jsx";
import { highlightMeta, polarityTone, prettyHighlightType } from "../components/MatchCard.jsx";
import { useBadgeTypeLookup, useHighlightTypeLookup } from "../api/queries.js";
import { Card } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { Button } from "../components/ui/Button.jsx";
import { Icon } from "../components/ui/Icon.jsx";
import { MapIcon } from "../components/ui/MapIcon.jsx";
import { Chip } from "../components/ui/Chip.jsx";
import { Empty, ErrorBox, Loading } from "../components/Loading.jsx";
import { aliasTag, displayName, fmtNumber, fmtPercent, fmtRelativeTime } from "../lib/format.js";

export function PlayerProfile() {
  const { steamId } = useParams();
  const [range, setRange] = useState(() => ({
    since: new Date(Date.now() - 30 * 24 * 3600 * 1000).toISOString(),
    until: null,
  }));
  const q = usePlayerProfile(steamId, range);
  const me = useCurrentUser();
  const isOwnProfile = me.data && String(me.data.steam_id) === String(steamId);

  if (q.isLoading) return <Loading label="loading profile…" />;
  if (q.isError) return <ErrorBox error={q.error} />;

  const p = q.data;
  const name = displayName(p);
  const alias = aliasTag(p);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <Button
        variant="ghost"
        size="sm"
        as={Link}
        to="/players"
        style={{ alignSelf: "flex-start", padding: "4px 8px", color: "var(--fg-3)" }}
      >
        <Icon name="arrowL" size={12} /> all players
      </Button>

      <Hero player={p} name={name} alias={alias} isOwnProfile={isOwnProfile} />

      <BadgesRow badges={p.badges ?? []} />

      <div
        style={{
          display: "flex",
          gap: 12,
          alignItems: "center",
          flexWrap: "wrap",
          justifyContent: "space-between",
        }}
      >
        <DateRangePicker value={range} onChange={setRange} />
        <RecordSummary stats={p.key_stats} />
      </div>

      <AggregateStrip stats={p.key_stats} />

      <div style={{ display: "grid", gridTemplateColumns: "3fr 2fr", gap: 16 }}>
        <TrendCard trend={p.trend} />
        <MapBreakdownCard rows={p.map_breakdown} />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 16 }}>
        <RecentMatchesCard rows={p.recent_matches} />
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <SynergyCard rows={p.synergy} />
          <RecentHighlightsCard rows={p.recent_highlights} />
        </div>
      </div>
    </div>
  );
}

// Title-case fallback for when the badge registry hasn't loaded yet (or
// when the backend has added a new badge that the cached registry response
// doesn't include). Capitalises each word so "uspicious_guy" → "Uspicious
// Guy" instead of "uspicious guy". The real label from the registry takes
// precedence whenever it's available.
function titleCaseFallback(key) {
  return key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function BadgesRow({ badges }) {
  const lookup = useBadgeTypeLookup();
  if (!badges || badges.length === 0) return null;
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
      {badges.map((key) => {
        const meta = lookup.get(key);
        const label = meta?.label ?? titleCaseFallback(key);
        const description = meta?.description ?? "";
        const polarity = meta?.polarity ?? "positive";
        const tone = polarityTone(polarity);
        return (
          <span
            key={key}
            title={description || undefined}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "4px 10px",
              borderRadius: 4,
              fontFamily: "var(--font-sans)",
              fontSize: 12,
              fontWeight: 500,
              color: tone.color,
              background: `color-mix(in oklab, ${tone.color} 12%, transparent)`,
              border: `1px solid color-mix(in oklab, ${tone.color} 30%, transparent)`,
            }}
          >
            <Icon name={tone.icon} size={11} style={{ color: tone.color }} />
            {label}
          </span>
        );
      })}
    </div>
  );
}


function Hero({ player: p, name, alias, isOwnProfile }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 24, flexWrap: "wrap" }}>
      <Avatar player={p} size={88} style={{ borderRadius: 6 }} />
      <div style={{ flex: 1, minWidth: 240 }}>
        <h1
          style={{
            fontSize: 44,
            fontWeight: 600,
            color: "var(--fg-0)",
            letterSpacing: "-0.02em",
            lineHeight: 1.05,
            margin: 0,
          }}
        >
          {name}
        </h1>
        <div style={{ display: "flex", alignItems: "center", gap: 12, marginTop: 6, flexWrap: "wrap" }}>
          {alias && (
            <span
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 13,
                color: "var(--fg-3)",
              }}
            >
              aka <span style={{ color: "var(--fg-2)" }}>{alias}</span>
            </span>
          )}
          {p.vac_status && p.vac_status !== "clean" && (
            <Chip tone="loss">{p.vac_status}</Chip>
          )}
        </div>
      </div>
      <div style={{ display: "flex", gap: 8, alignSelf: "flex-start" }}>
        {isOwnProfile && (
          <Button variant="secondary" size="sm" as={Link} to="/me">
            <Icon name="settings" size={12} />
            settings
          </Button>
        )}
        <Button
          variant="secondary"
          size="sm"
          as="a"
          href={`https://steamcommunity.com/profiles/${p.steam_id}`}
          target="_blank"
          rel="noreferrer"
        >
          <Icon name="ext" size={12} />
          steam profile
        </Button>
      </div>
    </div>
  );
}

function RecordSummary({ stats }) {
  if (!stats) return null;
  const wins = stats.wins ?? null;
  const losses = stats.losses ?? null;
  const winPct = stats.win_percent != null ? Math.round(stats.win_percent) : null;
  return (
    <span
      style={{
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        color: "var(--fg-3)",
        whiteSpace: "nowrap",
      }}
    >
      {stats.matches_played ?? "—"} matches
      {wins != null && (
        <>
          {" · "}
          <span style={{ color: "var(--positive)" }}>{wins} w</span>
        </>
      )}
      {losses != null && (
        <>
          {" · "}
          <span style={{ color: "var(--negative)" }}>{losses} l</span>
        </>
      )}
      {winPct != null && (
        <>
          {" · "}
          <span style={{ color: "var(--fg-1)" }}>{winPct}%</span> win rate
        </>
      )}
    </span>
  );
}

function AggregateStrip({ stats }) {
  if (!stats) {
    return <Empty>no stats in this window yet.</Empty>;
  }
  const tone = (v, good, bad) =>
    v == null ? "neutral" : v >= good ? "pos" : v < bad ? "neg" : "neutral";

  const items = [
    {
      label: "rating",
      value: fmtNumber(stats.rating_hltv, 2),
      sub: "hltv 2.1",
      tone: tone(stats.rating_hltv, 1.2, 0.9),
    },
    { label: "adr", value: fmtNumber(stats.adr, 0), sub: "dmg / round" },
    {
      label: "k/d",
      value: fmtNumber(stats.kd_ratio, 2),
      tone: tone(stats.kd_ratio, 1.1, 0.85),
    },
    {
      label: "kast",
      value: stats.kast_percent != null ? `${Math.round(stats.kast_percent)}%` : "—",
      sub: "kill / assist / survive / trade",
    },
    { label: "hs %", value: stats.headshot_percent != null ? `${Math.round(stats.headshot_percent)}%` : "—" },
    {
      label: "clutches",
      value:
        stats.clutches_won != null
          ? stats.clutches_total != null
            ? `${stats.clutches_won}/${stats.clutches_total}`
            : String(stats.clutches_won)
          : "—",
      sub:
        stats.clutches_won != null && stats.clutches_total
          ? `${Math.round((stats.clutches_won / stats.clutches_total) * 100)}% won`
          : null,
    },
    { label: "multi-k", value: stats.multi_kill_rounds ?? "—", sub: "3k+ rounds" },
  ];

  return (
    <Card padded={false}>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${items.length}, 1fr)` }}>
        {items.map((it, i) => (
          <Aggregate
            key={it.label}
            label={it.label}
            value={it.value}
            sub={it.sub}
            tone={it.tone}
            last={i === items.length - 1}
          />
        ))}
      </div>
    </Card>
  );
}

function Aggregate({ label, value, sub, tone = "neutral", last }) {
  const color =
    tone === "pos" ? "var(--positive)" : tone === "neg" ? "var(--negative)" : "var(--fg-0)";
  return (
    <div
      style={{
        padding: "16px 18px",
        borderRight: last ? "none" : "1px solid var(--border)",
      }}
    >
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 26,
          fontWeight: 500,
          fontVariantNumeric: "tabular-nums",
          color,
          lineHeight: 1,
          marginTop: 6,
        }}
      >
        {value}
      </div>
      {sub && (
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: "var(--fg-3)",
            marginTop: 6,
          }}
        >
          {sub}
        </div>
      )}
    </div>
  );
}

function TrendCard({ trend }) {
  return (
    <Card padded={false}>
      <SectionLabel>rating trend</SectionLabel>
      <div style={{ padding: 16, height: 200 }}>
        {trend && trend.length > 0 ? (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={trend.map((p, i) => ({ idx: i + 1, ...p }))} margin={{ top: 4, right: 10, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
              <XAxis dataKey="idx" stroke="var(--fg-3)" tick={{ fontSize: 10, fontFamily: "var(--font-mono)" }} />
              <YAxis stroke="var(--fg-3)" tick={{ fontSize: 10, fontFamily: "var(--font-mono)" }} domain={[0, "auto"]} />
              <Tooltip
                contentStyle={{
                  background: "var(--surface-1)",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--radius-md)",
                  fontFamily: "var(--font-mono)",
                  fontSize: 12,
                }}
                formatter={(v) => [Number(v).toFixed(2), "rating"]}
                labelFormatter={(i) => {
                  const point = trend[i - 1];
                  return point ? `${point.map} · ${fmtRelativeTime(point.played_at)}` : "";
                }}
              />
              <Area
                type="monotone"
                dataKey="rating_hltv"
                stroke="var(--positive)"
                fill="color-mix(in oklab, var(--positive) 16%, transparent)"
                strokeWidth={1.5}
                dot={{ r: 2 }}
              />
            </AreaChart>
          </ResponsiveContainer>
        ) : (
          <Empty>no matches in this window.</Empty>
        )}
      </div>
    </Card>
  );
}

function MapBreakdownCard({ rows }) {
  return (
    <Card padded={false}>
      <SectionLabel>per-map breakdown</SectionLabel>
      {!rows || rows.length === 0 ? (
        <div style={{ padding: 20 }}>
          <Empty>no map breakdown in this window.</Empty>
        </div>
      ) : (
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr>
              {["map", "played", "win %", "rating", "adr"].map((h, i) => (
                <th
                  key={h}
                  style={{
                    textAlign: i === 0 ? "left" : "right",
                    padding: "8px 14px",
                    fontFamily: "var(--font-mono)",
                    fontSize: 10,
                    color: "var(--fg-3)",
                    textTransform: "uppercase",
                    letterSpacing: "0.08em",
                    fontWeight: 500,
                    borderBottom: "1px solid var(--border)",
                  }}
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const last = i === rows.length - 1;
              const bottom = last ? "none" : "1px solid var(--border)";
              const winColor =
                r.win_percent == null
                  ? "var(--fg-1)"
                  : r.win_percent >= 60
                    ? "var(--positive)"
                    : r.win_percent < 40
                      ? "var(--negative)"
                      : "var(--fg-1)";
              const ratingColor =
                r.rating_hltv == null
                  ? "var(--fg-1)"
                  : r.rating_hltv >= 1.2
                    ? "var(--positive)"
                    : r.rating_hltv < 0.9
                      ? "var(--negative)"
                      : "var(--fg-1)";
              return (
                <tr key={r.map}>
                  <td style={{ padding: "8px 14px", fontSize: 13, color: "var(--fg-1)", borderBottom: bottom }}>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                      <MapIcon map={r.map} size={20} title={r.map} />
                      {r.map}
                    </span>
                  </td>
                  <td style={cell12(bottom, "var(--fg-2)")}>{r.matches_played ?? "—"}</td>
                  <td style={cell12(bottom, winColor)}>{fmtPercent(r.win_percent, 0)}</td>
                  <td style={cell12(bottom, ratingColor)}>{fmtNumber(r.rating_hltv, 2)}</td>
                  <td style={cell12(bottom)}>{fmtNumber(r.adr, 0)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function RecentMatchesCard({ rows }) {
  return (
    <Card padded={false}>
      <SectionLabel>recent matches</SectionLabel>
      {!rows || rows.length === 0 ? (
        <div style={{ padding: 20 }}>
          <Empty>no matches in this window.</Empty>
        </div>
      ) : (
        rows.map((m) => <CompactMatchRow key={m.match_id} row={m} />)
      )}
    </Card>
  );
}

function CompactMatchRow({ row: m }) {
  const tone = m.won === true ? "win" : m.won === false ? "loss" : "draw";
  const ratingColor =
    m.rating_hltv == null
      ? "var(--fg-1)"
      : m.rating_hltv >= 1.2
        ? "var(--positive)"
        : m.rating_hltv < 0.85
          ? "var(--negative)"
          : "var(--fg-1)";
  const mapLabel = prettyMap(m.map);
  const typeLabel = m.match_type || "premier";
  return (
    <Link
      to={`/match/${m.match_id}`}
      style={{
        display: "grid",
        gridTemplateColumns: "60px 1fr 110px 100px 90px 16px",
        alignItems: "center",
        gap: 14,
        padding: "10px 18px",
        borderTop: "1px solid var(--border)",
        textDecoration: "none",
        borderBottom: "none",
        color: "inherit",
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
      onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
    >
      <div
        title={mapLabel}
        style={{
          width: 56,
          height: 30,
          borderRadius: "var(--radius-sm)",
          background: "var(--surface-2)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <MapIcon map={m.map} size={26} title={mapLabel} />
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 3, minWidth: 0 }}>
        <span style={{ fontSize: 13, color: "var(--fg-1)" }}>{mapLabel}</span>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            flexWrap: "wrap",
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
          }}
        >
          <span>
            {typeLabel} · {fmtRelativeTime(m.played_at)}
          </span>
          {m.friends?.length > 0 && <TeammateAvatars friends={m.friends} />}
        </div>
      </div>
      <Chip tone={tone}>
        {m.won === true ? "win" : m.won === false ? "loss" : "draw"}{" "}
        {m.team_score ?? "—"}–{m.opponent_score ?? "—"}
      </Chip>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 13,
          fontVariantNumeric: "tabular-nums",
          color: "var(--fg-1)",
        }}
      >
        {m.kills ?? "—"}
        <span style={{ color: "var(--fg-3)" }}>/</span>
        {m.deaths ?? "—"}
        <span style={{ color: "var(--fg-3)", fontSize: 11, marginLeft: 4 }}>k/d</span>
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 13,
          fontVariantNumeric: "tabular-nums",
          color: ratingColor,
        }}
      >
        ★ {fmtNumber(m.rating_hltv, 2)}
      </span>
      <Icon name="chevronR" size={12} style={{ color: "var(--fg-3)" }} />
    </Link>
  );
}

function TeammateAvatars({ friends }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
      {friends.map((f) => (
        <span
          key={f.steam_id}
          title={displayName(f)}
          style={{ display: "inline-flex" }}
        >
          <Avatar player={f} size={16} />
        </span>
      ))}
    </span>
  );
}

function prettyMap(map) {
  if (!map) return "unknown";
  return map.replace(/^de_/i, "");
}

function SynergyCard({ rows }) {
  return (
    <Card padded={false}>
      <SectionLabel>synergy · win rate paired with</SectionLabel>
      {!rows || rows.length === 0 ? (
        <div style={{ padding: 20 }}>
          <Empty>no teammates yet.</Empty>
        </div>
      ) : (
        <div style={{ padding: "8px 0" }}>
          {rows.map((s, i) => {
            const pct = s.win_percent_together;
            const color =
              pct == null
                ? "var(--fg-1)"
                : pct >= 60
                  ? "var(--positive)"
                  : pct < 45
                    ? "var(--negative)"
                    : "var(--fg-2)";
            return (
              <Link
                key={s.teammate_steam_id}
                to={`/players/${s.teammate_steam_id}`}
                style={{
                  display: "grid",
                  gridTemplateColumns: "1fr 1fr 60px",
                  gap: 12,
                  alignItems: "center",
                  padding: "8px 18px",
                  textDecoration: "none",
                  borderBottom: i < rows.length - 1 ? "1px solid var(--border)" : "none",
                  color: "inherit",
                  transition: "background var(--dur-fast)",
                }}
                onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
                onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <Avatar
                    player={{
                      steam_id: s.teammate_steam_id,
                      avatar_url: s.teammate_avatar_url,
                      alias: s.teammate_alias,
                      display_name: s.teammate_display_name,
                    }}
                    size={22}
                  />
                  <span style={{ fontSize: 13, color: "var(--fg-1)" }}>
                    {s.teammate_alias || s.teammate_display_name || s.teammate_steam_id}
                  </span>
                </div>
                <div
                  style={{
                    height: 4,
                    background: "var(--surface-3)",
                    borderRadius: 999,
                    overflow: "hidden",
                  }}
                >
                  <div style={{ height: "100%", width: `${pct ?? 0}%`, background: color }} />
                </div>
                <span
                  style={{
                    fontFamily: "var(--font-mono)",
                    fontSize: 13,
                    fontVariantNumeric: "tabular-nums",
                    textAlign: "right",
                    color,
                  }}
                >
                  {pct != null ? `${Math.round(pct)}%` : "—"}
                </span>
              </Link>
            );
          })}
        </div>
      )}
    </Card>
  );
}

function HighlightRow({ h, last }) {
  const tone = polarityTone(h.polarity);
  const types = useHighlightTypeLookup();
  const meta = highlightMeta(types, h.type);
  return (
    <Link
      key={h.id}
      to={`/match/${h.match_id}`}
      title={meta.description || undefined}
      style={{
        display: "grid",
        gridTemplateColumns: "auto 1fr auto",
        gap: 10,
        alignItems: "center",
        padding: "8px 18px",
        textDecoration: "none",
        borderBottom: last ? "none" : "1px solid var(--border)",
        color: "inherit",
        transition: "background var(--dur-fast)",
      }}
      onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
    >
      <Icon name={tone.icon} size={12} style={{ color: tone.color }} />
      <div>
        <div style={{ fontSize: 13, color: "var(--fg-1)" }}>
          {meta.label}
        </div>
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: "var(--fg-3)",
          }}
        >
          {h.map} · {fmtRelativeTime(h.played_at)} · r{h.round_number}
        </div>
      </div>
      <Icon name="chevronR" size={12} style={{ color: "var(--fg-3)" }} />
    </Link>
  );
}

function RecentHighlightsCard({ rows }) {
  // Split by polarity. Neutrals (rare) fold into the positive section. Show
  // up to 5 of each polarity bucket.
  const positives = (rows ?? [])
    .filter((h) => (h.polarity ?? "positive") !== "lowlight")
    .slice(0, 5);
  const lowlights = (rows ?? [])
    .filter((h) => h.polarity === "lowlight")
    .slice(0, 5);

  if ((!positives || positives.length === 0) && (!lowlights || lowlights.length === 0)) {
    return (
      <Card padded={false}>
        <SectionLabel>recent highlights</SectionLabel>
        <div style={{ padding: 20 }}>
          <Empty>no highlights yet. fragmaster.</Empty>
        </div>
      </Card>
    );
  }

  return (
    <>
      {positives.length > 0 && (
        <Card padded={false}>
          <SectionLabel>recent highlights</SectionLabel>
          <div style={{ borderTop: "1px solid var(--border)" }}>
            {positives.map((h, i) => (
              <HighlightRow key={h.id} h={h} last={i === positives.length - 1} />
            ))}
          </div>
        </Card>
      )}
      {lowlights.length > 0 && (
        <Card padded={false}>
          <SectionLabel>recent lowlights</SectionLabel>
          <div style={{ borderTop: "1px solid var(--border)" }}>
            {lowlights.map((h, i) => (
              <HighlightRow key={h.id} h={h} last={i === lowlights.length - 1} />
            ))}
          </div>
        </Card>
      )}
    </>
  );
}

function SectionLabel({ children }) {
  return (
    <div
      style={{
        padding: "14px 18px",
        borderBottom: "1px solid var(--border)",
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        color: "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
      }}
    >
      {children}
    </div>
  );
}

function cell12(bottomBorder, color = "var(--fg-1)") {
  return {
    padding: "8px 14px",
    textAlign: "right",
    borderBottom: bottomBorder,
    fontFamily: "var(--font-mono)",
    fontVariantNumeric: "tabular-nums",
    fontSize: 12,
    color,
  };
}
