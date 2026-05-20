// Leaderboard — friends ranked by a selectable metric.
//
// The real API only returns the single sorted metric value (rank / player /
// matches / metric_value), not the full 7-column table from the design kit.
// We keep that constraint and render a 4-column layout, but with the kit's
// chrome (filter strip + ranked rows + medal badge for top 3).

import { useState } from "react";
import { Link } from "react-router-dom";
import { useLeaderboard } from "../api/queries.js";
import { DateRangePicker } from "../components/DateRangePicker.jsx";
import { Card } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { Empty, ErrorBox, Loading } from "../components/Loading.jsx";
import { aliasTag, displayName, fmtNumber } from "../lib/format.js";

const METRICS = [
  { value: "rating_hltv",              label: "hltv rating 2.1",       digits: 2 },
  { value: "kd_ratio",                 label: "k/d",                   digits: 2 },
  { value: "adr",                      label: "adr",                   digits: 0 },
  { value: "kast_percent",             label: "kast %",                digits: 1 },
  { value: "headshot_percent",         label: "hs %",                  digits: 1 },
  { value: "win_percent",              label: "win %",                 digits: 1 },
  { value: "util_damage_per_round",    label: "util dmg / round",      digits: 1 },
  { value: "clutches_won",             label: "clutches won",          digits: 0 },
  { value: "multi_kill_rounds",        label: "multi-kill rounds",     digits: 0 },
  { value: "opening_duel_win_percent", label: "opening duel win %",    digits: 1 },
  { value: "first_kill_percent",       label: "first-kill %",          digits: 1 },
  { value: "survival_percent",         label: "survival %",            digits: 1 },
];

export function Leaderboard() {
  const defaultSince = new Date(Date.now() - 30 * 24 * 3600 * 1000).toISOString();
  const [metric, setMetric] = useState("rating_hltv");
  const [range, setRange] = useState({ since: defaultSince, until: null });
  const [map, setMap] = useState("");
  const [minMatches, setMinMatches] = useState(5);

  const q = useLeaderboard({
    metric,
    since: range.since,
    until: range.until,
    map: map || undefined,
    min_matches: minMatches,
  });

  const activeMetric = METRICS.find((m) => m.value === metric) ?? METRICS[0];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      <div>
        <h1
          style={{
            fontSize: 32,
            fontWeight: 600,
            color: "var(--fg-0)",
            letterSpacing: "-0.02em",
            margin: 0,
          }}
        >
          leaderboard
        </h1>
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-3)",
            marginTop: 4,
          }}
        >
          rank by {activeMetric.label}
          {range.since ? " · last 30 days" : " · all time"} · {map || "any map"}
        </div>
      </div>

      <Card
        style={{
          display: "grid",
          gridTemplateColumns: "auto auto auto auto 1fr",
          gap: 18,
          alignItems: "end",
          padding: "12px 16px",
        }}
      >
        <Selector
          label="rank by"
          value={metric}
          onChange={setMetric}
          options={METRICS.map((m) => [m.value, m.label])}
        />
        <Selector
          label="map"
          value={map}
          onChange={setMap}
          options={[["", "any map"], ["mirage", "mirage"], ["inferno", "inferno"], ["nuke", "nuke"], ["ancient", "ancient"], ["anubis", "anubis"], ["vertigo", "vertigo"], ["dust2", "dust2"], ["train", "train"]]}
        />
        <Selector
          label="min matches"
          value={String(minMatches)}
          onChange={(v) => setMinMatches(Number(v))}
          options={[
            ["1", "1"],
            ["3", "3"],
            ["5", "5"],
            ["10", "10"],
            ["20", "20"],
          ]}
        />
        <div>
          <Eyebrow>window</Eyebrow>
          <DateRangePicker value={range} onChange={setRange} />
        </div>
        <div
          style={{
            marginLeft: "auto",
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
            textAlign: "right",
            whiteSpace: "nowrap",
          }}
        >
          {q.data?.rows?.length ?? 0} qualify
        </div>
      </Card>

      {q.isLoading && <Loading label="ranking…" />}
      {q.isError && <ErrorBox error={q.error} />}
      {q.isSuccess && q.data.rows.length === 0 && (
        <div
          style={{
            padding: 40,
            textAlign: "center",
            color: "var(--fg-3)",
            fontSize: 13,
            border: "1px dashed var(--border)",
            borderRadius: "var(--radius-lg)",
          }}
        >
          no one meets these filters yet. lower the bar.
        </div>
      )}

      {q.isSuccess && q.data.rows.length > 0 && (
        <Card padded={false}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                {["#", "player", "matches", activeMetric.label].map((h, i) => (
                  <th
                    key={i}
                    style={{
                      textAlign: i <= 1 ? "left" : "right",
                      padding: "10px 14px",
                      fontFamily: "var(--font-mono)",
                      fontSize: 10,
                      color: "var(--fg-3)",
                      textTransform: "uppercase",
                      letterSpacing: "0.08em",
                      fontWeight: 500,
                      borderBottom: "1px solid var(--border)",
                      whiteSpace: "nowrap",
                    }}
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {q.data.rows.map((r) => (
                <Row key={r.steam_id} row={r} digits={activeMetric.digits} />
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
          lineHeight: 1.6,
        }}
      >
        rating · hltv 2.1 formula · weighted blend of impact, kast, dpr, kpr,
        survivors-per-round.
      </div>
    </div>
  );
}

function Row({ row: r, digits }) {
  const medal = r.rank === 1 ? "1st" : r.rank === 2 ? "2nd" : r.rank === 3 ? "3rd" : `${r.rank}.`;
  const rankColor = r.rank <= 3 ? "var(--accent)" : "var(--fg-3)";
  return (
    <tr
      style={{ cursor: "pointer", transition: "background var(--dur-fast)" }}
      onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
    >
      <td
        style={{
          padding: "12px 14px",
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          color: rankColor,
          borderBottom: "1px solid var(--border)",
        }}
      >
        {medal}
      </td>
      <td style={{ padding: "12px 14px", borderBottom: "1px solid var(--border)" }}>
        <Link
          to={`/players/${r.steam_id}`}
          style={{
            display: "flex",
            alignItems: "center",
            gap: 10,
            textDecoration: "none",
            borderBottom: "none",
            color: "inherit",
          }}
        >
          <Avatar player={r} size={28} />
          <div>
            <div style={{ fontSize: 14, color: "var(--fg-1)" }}>{displayName(r)}</div>
            <div
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 11,
                color: "var(--fg-3)",
              }}
            >
              {aliasTag(r) ? `aka ${aliasTag(r)}` : r.steam_id}
            </div>
          </div>
        </Link>
      </td>
      <td
        style={{
          padding: "12px 14px",
          textAlign: "right",
          borderBottom: "1px solid var(--border)",
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 13,
          color: "var(--fg-2)",
        }}
      >
        {r.matches_played ?? "—"}
      </td>
      <td
        style={{
          padding: "12px 14px",
          textAlign: "right",
          borderBottom: "1px solid var(--border)",
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 13,
          color: "var(--fg-1)",
        }}
      >
        {fmtNumber(r.metric_value, digits)}
      </td>
    </tr>
  );
}

function Eyebrow({ children }) {
  return (
    <div
      style={{
        fontFamily: "var(--font-mono)",
        fontSize: 10,
        color: "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
        marginBottom: 4,
      }}
    >
      {children}
    </div>
  );
}

function Selector({ label, value, onChange, options }) {
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <Eyebrow>{label}</Eyebrow>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        style={{
          appearance: "none",
          WebkitAppearance: "none",
          background: "var(--surface-2)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-xs)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          padding: "6px 10px",
          cursor: "pointer",
          outline: "none",
        }}
      >
        {options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </select>
    </label>
  );
}

