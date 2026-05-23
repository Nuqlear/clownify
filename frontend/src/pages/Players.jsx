// Players — sortable table of the regulars, with map / window / min-matches
// / friend-subset filters. Click any column header to sort by that stat.
//
// URL state in ?sort / ?dir / ?map (CSV) / ?min_matches / ?since / ?until /
// ?friends so views are shareable.

import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { useLeaderboard } from "../api/queries.js";
import { useMatchTypeFilter } from "../hooks/useMatchTypeFilter.js";
import { useSeasonFilter } from "../hooks/useSeasonFilter.js";
import { DateRangePicker } from "../components/DateRangePicker.jsx";
import { FriendFilter } from "../components/FriendFilter.jsx";
import { Card } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { CsRatingBadge, InhouseRatingBadge } from "../components/ui/CsRatingBadge.jsx";
import { Icon } from "../components/ui/Icon.jsx";
import { ErrorBox, Loading } from "../components/Loading.jsx";
import { aliasTag, displayName, fmtNumber, fmtRelativeTime } from "../lib/format.js";
import { MAP_SLUGS, mapMeta } from "../lib/maps.js";

const COLUMNS = [
  { key: "rank",         label: "#",          width: 36,  align: "left",  sortable: false },
  { key: "player",       label: "player",     width: null, align: "left",  sortable: true,
    title: "display name (click to sort A→Z)" },
  { key: "premier_rank_current", label: "PR", width: 80, align: "left", sortable: true,
    title: "current Premier Rating — latest known value (all-time, ignores window filter)" },
  { key: "inhouse_rating_current", label: "IHR", width: 80, align: "left", sortable: true,
    title: "current inhouse rating for the season selected in the topbar (or the active season)" },
  { key: "matches",      label: "matches",    width: 80,  align: "right", sortable: true,
    title: "matches played in the selected window" },
  { key: "rating_hltv",  label: "hltv",       width: 80,  align: "right", sortable: true,
    title: "HLTV 2.1 rating averaged per match",
    fmt: (v) => fmtNumber(v, 2) },
  { key: "kd_ratio",     label: "k/d",        width: 70,  align: "right", sortable: true,
    title: "kills ÷ deaths, averaged per match",
    fmt: (v) => fmtNumber(v, 2) },
  { key: "adr",          label: "adr",        width: 70,  align: "right", sortable: true,
    title: "average HP damage per round (HP-clamped)",
    fmt: (v) => fmtNumber(v, 0) },
  { key: "kast_percent", label: "kast",       width: 70,  align: "right", sortable: true,
    title: "% of rounds with a kill, assist, survival, or trade",
    fmt: (v) => pct(v) },
  { key: "headshot_percent", label: "hs%",    width: 70,  align: "right", sortable: true,
    title: "% of kills that were headshots",
    fmt: (v) => pct(v) },
  { key: "opening_duel_win_percent", label: "open%", width: 70, align: "right", sortable: true,
    title: "opening-duel win % — fraction of round-opening duels you came out of alive",
    fmt: (v) => pct(v) },
  { key: "util_damage_per_round", label: "util/r", width: 70, align: "right", sortable: true,
    title: "utility damage per round (HE + molotov + incendiary)",
    fmt: (v) => fmtNumber(v, 1) },
  { key: "enemies_flashed_per_round", label: "flash/r", width: 80, align: "right", sortable: true,
    title: "enemies blinded per round (across all flashbangs)",
    fmt: (v) => fmtNumber(v, 2) },
  { key: "clutches", label: "cl", width: 80, align: "right", sortable: true,
    title: "clutches won / attempted across 1v1–1v5 (sorts by win rate)" },
  { key: "win_percent",  label: "win%",       width: 70,  align: "right", sortable: true,
    title: "match win rate (ties excluded)",
    fmt: (v) => pct(v) },
  { key: "last_match_played_at", label: "last played", width: 120, align: "right", sortable: true,
    title: "when this player last appeared in a match",
    fmt: (v) => (v ? fmtRelativeTime(v) : "—") },
];

const DEFAULT_SORT = "rating_hltv";
const DEFAULT_DIR = "desc";

export function Players() {
  const [search, setSearch] = useSearchParams();
  const maps = parseCsv(search.get("map"));
  const minMatches = clampInt(search.get("min_matches"), 1, 1000, 1);
  const since = search.get("since") || null;
  const until = search.get("until") || null;
  const friends = parseCsv(search.get("friends"));
  const sortKey = search.get("sort") || DEFAULT_SORT;
  const sortDir = search.get("dir") === "asc" ? "asc" : "desc";

  const setParam = (key, value) => {
    const sp = new URLSearchParams(search);
    if (value == null || value === "" || (Array.isArray(value) && value.length === 0)) {
      sp.delete(key);
    } else if (Array.isArray(value)) {
      sp.set(key, value.join(","));
    } else {
      sp.set(key, String(value));
    }
    setSearch(sp, { replace: true });
  };

  const toggleSort = (key) => {
    const sp = new URLSearchParams(search);
    if (key === sortKey) {
      sp.set("dir", sortDir === "desc" ? "asc" : "desc");
    } else {
      sp.set("sort", key);
      // Sensible default direction per column: numeric stats default desc
      // (higher is better); player name defaults asc (A→Z).
      sp.set("dir", key === "player" ? "asc" : "desc");
    }
    setSearch(sp, { replace: true });
  };

  // Always fetch with a stable backend metric; we re-sort on the client so
  // any column header is clickable without round-tripping. The response
  // already carries the strip stats per row.
  const [source] = useMatchTypeFilter();
  const [seasonId] = useSeasonFilter();
  // Always forward the topbar season — backend ignores it for row filtering
  // when source=premier (no inhouse rows in play), but the IHR column needs
  // it to look up the season-scoped rating regardless of source.
  const q = useLeaderboard({
    metric: "rating_hltv",
    since,
    until,
    map: maps.length ? maps.join(",") : undefined,
    min_matches: minMatches,
    friends,
    match_type: source,
    season_id: seasonId ?? undefined,
  });

  const rows = q.data?.rows ?? [];
  const sortedRows = sortRows(rows, sortKey, sortDir);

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
          players
        </h1>
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-3)",
            marginTop: 4,
          }}
        >
          {sortedRows.length} qualify · click any column to sort
        </div>
      </div>

      <Card
        style={{
          display: "grid",
          gridTemplateColumns: "auto auto auto 1fr auto",
          gap: 18,
          alignItems: "end",
          padding: "12px 16px",
        }}
      >
        <MapMultiSelect
          selected={maps}
          onChange={(v) => setParam("map", v)}
        />
        <NumberField
          label="min matches"
          value={minMatches}
          onChange={(v) => setParam("min_matches", v)}
        />
        <div>
          <Eyebrow>window</Eyebrow>
          <DateRangePicker
            value={{ since, until }}
            onChange={({ since: s, until: u }) => {
              const sp = new URLSearchParams(search);
              if (s) sp.set("since", s); else sp.delete("since");
              if (u) sp.set("until", u); else sp.delete("until");
              setSearch(sp, { replace: true });
            }}
          />
        </div>
        <div />
        <FriendFilter selected={friends} onChange={(v) => setParam("friends", v)} />
      </Card>

      {q.isLoading && <Loading label="loading…" />}
      {q.isError && <ErrorBox error={q.error} />}
      {q.isSuccess && sortedRows.length === 0 && (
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
          {source === "inhouse" ? (
            <>
              no inhouse matches yet — admins can create one from{" "}
              <Link to="/admin/inhouse/lobbies/new" style={{ color: "var(--accent)" }}>
                /admin/inhouse/lobbies/new
              </Link>
              .
            </>
          ) : (
            "no one meets these filters yet. lower the bar."
          )}
        </div>
      )}

      {q.isSuccess && sortedRows.length > 0 && (
        <Card padded={false} style={{ overflow: "hidden" }}>
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 1200 }}>
              <thead>
                <tr>
                  {COLUMNS.map((c) => (
                    <ColumnHeader
                      key={c.key}
                      col={c}
                      active={sortKey === c.key}
                      dir={sortDir}
                      onClick={() => c.sortable && toggleSort(c.key)}
                    />
                  ))}
                </tr>
              </thead>
              <tbody>
                {sortedRows.map((r, i) => (
                  <Row key={r.steam_id} row={r} rank={i + 1} />
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}

function ColumnHeader({ col, active, dir, onClick }) {
  const title = col.title
    ? (col.sortable ? `${col.title} · click to sort` : col.title)
    : (col.sortable ? "click to sort" : undefined);
  return (
    <th
      onClick={col.sortable ? onClick : undefined}
      title={title}
      style={{
        textAlign: col.align,
        padding: "10px 14px",
        fontFamily: "var(--font-mono)",
        fontSize: 10,
        color: active ? "var(--fg-1)" : "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
        fontWeight: 500,
        borderBottom: "1px solid var(--border)",
        whiteSpace: "nowrap",
        cursor: col.sortable ? "pointer" : "default",
        userSelect: "none",
        width: col.width ?? undefined,
      }}
    >
      <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
        <span>{col.label}</span>
        {active && <SortArrow dir={dir} />}
      </span>
    </th>
  );
}

function SortArrow({ dir }) {
  return (
    <span
      aria-hidden="true"
      style={{
        fontSize: 9,
        color: "var(--accent)",
        lineHeight: 1,
      }}
    >
      {dir === "desc" ? "▼" : "▲"}
    </span>
  );
}

function Row({ row, rank }) {
  const name = displayName(row);
  const alias = aliasTag(row);
  return (
    <tr
      style={{
        cursor: "pointer",
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
      onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
    >
      <td style={cell({ color: rank <= 3 ? "var(--accent)" : "var(--fg-3)" })}>
        {rank}
      </td>
      <td style={cell({ align: "left" })}>
        <Link
          to={`/players/${row.steam_id}`}
          style={{ display: "flex", alignItems: "center", gap: 10, textDecoration: "none", borderBottom: "none", color: "inherit" }}
        >
          <Avatar player={row} size={28} />
          <div style={{ minWidth: 0 }}>
            <div style={{ fontSize: 13, color: "var(--fg-1)", whiteSpace: "nowrap" }}>{name}</div>
            {alias && (
              <div style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
                aka {alias}
              </div>
            )}
          </div>
        </Link>
      </td>
      <td style={cell({ align: "left" })}>
        <CsRatingBadge rating={row.premier_rank_current} />
      </td>
      <td style={cell({ align: "left" })}>
        <InhouseRatingBadge rating={row.inhouse_rating_current} />
      </td>
      <td style={cellMono()}>{row.matches_played ?? "—"}</td>
      <td style={cellMono({ color: ratingColor(row.rating_hltv) })}>
        {fmtNumber(row.rating_hltv, 2)}
      </td>
      <td style={cellMono()}>{fmtNumber(row.kd_ratio, 2)}</td>
      <td style={cellMono()}>{fmtNumber(row.adr, 0)}</td>
      <td style={cellMono()}>{pct(row.kast_percent)}</td>
      <td style={cellMono()}>{pct(row.headshot_percent)}</td>
      <td style={cellMono()}>{pct(row.opening_duel_win_percent)}</td>
      <td style={cellMono()}>{fmtNumber(row.util_damage_per_round, 1)}</td>
      <td style={cellMono()}>{fmtNumber(row.enemies_flashed_per_round, 2)}</td>
      <td style={cellMono()}>{fmtWonAtt(row.clutches_won, row.clutches_attempted)}</td>
      <td style={cellMono()}>{pct(row.win_percent)}</td>
      <td style={cellMono({ color: "var(--fg-3)" })}>
        {row.last_match_played_at ? fmtRelativeTime(row.last_match_played_at) : "—"}
      </td>
    </tr>
  );
}

function cell({ align = "left", color = "var(--fg-1)" } = {}) {
  return {
    padding: "10px 14px",
    fontSize: 13,
    color,
    borderBottom: "1px solid var(--border)",
    textAlign: align,
  };
}

function cellMono({ color = "var(--fg-1)" } = {}) {
  return {
    padding: "10px 14px",
    fontFamily: "var(--font-mono)",
    fontVariantNumeric: "tabular-nums",
    fontSize: 13,
    color,
    borderBottom: "1px solid var(--border)",
    textAlign: "right",
    whiteSpace: "nowrap",
  };
}

function MapMultiSelect({ selected, onChange }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const toggle = (slug) => {
    onChange(selected.includes(slug) ? selected.filter((s) => s !== slug) : [...selected, slug]);
  };

  const label = selected.length === 0
    ? "any map"
    : selected.length === 1
      ? selected[0]
      : `${selected.length} maps`;

  return (
    <div ref={rootRef} style={{ position: "relative", display: "flex", flexDirection: "column", gap: 4 }}>
      <Eyebrow>maps</Eyebrow>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        style={{
          ...selectStyle,
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 8,
          minWidth: 130,
          textAlign: "left",
        }}
      >
        <span>{label}</span>
        <Icon name="chevronD" size={12} style={{ color: "var(--fg-3)" }} />
      </button>
      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 4px)",
            left: 0,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 6,
            zIndex: 20,
            minWidth: 180,
          }}
        >
          {selected.length > 0 && (
            <button
              type="button"
              onClick={() => onChange([])}
              style={{
                width: "100%",
                background: "none",
                border: "none",
                padding: "6px 8px",
                fontFamily: "var(--font-mono)",
                fontSize: 10,
                color: "var(--fg-3)",
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                cursor: "pointer",
                textAlign: "left",
              }}
            >
              clear ({selected.length})
            </button>
          )}
          {MAP_SLUGS.map((slug) => {
            const meta = mapMeta(slug);
            const checked = selected.includes(slug);
            return (
              <div
                key={slug}
                onClick={() => toggle(slug)}
                style={{
                  display: "grid",
                  gridTemplateColumns: "16px 1fr",
                  gap: 10,
                  alignItems: "center",
                  padding: "6px 8px",
                  borderRadius: "var(--radius-sm)",
                  cursor: "pointer",
                  background: checked ? "var(--surface-2)" : "transparent",
                }}
                onMouseEnter={(e) => {
                  if (!checked) e.currentTarget.style.background = "var(--surface-2)";
                }}
                onMouseLeave={(e) => {
                  if (!checked) e.currentTarget.style.background = "transparent";
                }}
              >
                <div
                  style={{
                    width: 14,
                    height: 14,
                    borderRadius: 3,
                    border: "1.5px solid " + (checked ? "var(--accent)" : "var(--border-strong)"),
                    background: checked ? "var(--accent)" : "transparent",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  {checked && (
                    <svg viewBox="0 0 12 12" width="10" height="10">
                      <path d="M2 6.5 L5 9 L10 3.5" fill="none" stroke="var(--on-accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  )}
                </div>
                <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: meta.color }}>
                  {slug}
                </span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function NumberField({ label, value, onChange }) {
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <Eyebrow>{label}</Eyebrow>
      <input
        type="number"
        min="1"
        value={value}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (Number.isFinite(n) && n >= 1) onChange(n);
        }}
        style={{ ...selectStyle, width: 80 }}
      />
    </label>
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

const selectStyle = {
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
};

function sortRows(rows, key, dir) {
  if (!rows.length) return rows;
  const mult = dir === "desc" ? -1 : 1;
  const get = (r) => {
    if (key === "matches") return r.matches_played ?? -Infinity;
    if (key === "player") {
      const n = (r.display_name || r.alias || r.steam_id || "").toLowerCase();
      return n;
    }
    if (key === "last_match_played_at") {
      return r.last_match_played_at ? new Date(r.last_match_played_at).getTime() : -Infinity;
    }
    if (key === "clutches") {
      // Sort by win rate (won / attempted). 0 attempts ⇒ sorts to bottom.
      const att = r.clutches_attempted ?? 0;
      if (!att) return -Infinity;
      return (r.clutches_won ?? 0) / att;
    }
    return r[key] ?? -Infinity;
  };
  return [...rows].sort((a, b) => {
    const av = get(a);
    const bv = get(b);
    if (typeof av === "string" && typeof bv === "string") return av.localeCompare(bv) * mult;
    return (av < bv ? -1 : av > bv ? 1 : 0) * mult;
  });
}

function ratingColor(r) {
  if (r == null) return "var(--fg-3)";
  if (r >= 1.2) return "var(--positive)";
  if (r < 0.9) return "var(--negative)";
  return "var(--fg-1)";
}

function pct(v) {
  return v != null ? `${Math.round(v)}%` : "—";
}

function fmtWonAtt(won, att) {
  if (att == null || att === 0) return "—";
  return `${won ?? 0}/${att}`;
}

function parseCsv(raw) {
  if (!raw) return [];
  return raw.split(",").map((s) => s.trim()).filter(Boolean);
}

function clampInt(raw, lo, hi, fallback) {
  if (raw == null || raw === "") return fallback;
  const n = parseInt(raw, 10);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(hi, Math.max(lo, n));
}
