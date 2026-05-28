// Records — the hall-of-fame complement to the leaderboard. Where the
// leaderboard ranks averages, this ranks single peaks (highest-ADR match
// ever, most kills in one game) plus cross-match extremes (lifetime totals,
// streaks, inhouse rating swings).
//
// Page structure (design: "featured strip + grouped rows"):
//   1. Record Holders band — who holds the most records (social anchor).
//   2. Per section: a few marquee records as large hero tiles, then the rest
//      as tight one-line rows, themed into subgroups.
//
// Presentation lives in LAYOUT below — the backend is a pure data provider
// (flat sections of records keyed by id); LAYOUT decides which records are
// marquee and how the long Hall-of-Fame tail is grouped. Records missing
// from the payload (filtered out, or value 0 / "unclaimed") are handled per
// the rules in the row/tile components.
//
// Match-type + season come from the global topbar; map / window / friend
// filters live in-page (URL state in ?map / ?since / ?until / ?friends).

import { Link, useSearchParams } from "react-router-dom";

import { useRecords } from "../api/queries.js";
import { useMatchTypeFilter } from "../hooks/useMatchTypeFilter.js";
import { useSeasonFilter } from "../hooks/useSeasonFilter.js";
import { DateRangePicker } from "../components/DateRangePicker.jsx";
import { FriendFilter } from "../components/FriendFilter.jsx";
import { MapMultiSelect } from "../components/MapMultiSelect.jsx";
import { Card } from "../components/ui/Card.jsx";
import { Coin } from "../components/ui/Coin.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { SectionHeader } from "../components/ui/SectionHeader.jsx";
import { ErrorBox, Loading } from "../components/Loading.jsx";
import { aliasTag, displayName, fmtDateTime } from "../lib/format.js";
import { mapMeta } from "../lib/maps.js";

// Per-block presentation. `section` keys into the backend payload; `marquee`
// lists the records to feature as hero tiles; `groups` carves the remaining
// records into themed subgroups (Hall of Fame only). Blocks without `groups`
// render all of the section's records as one unlabelled group.
const LAYOUT = [
  {
    section: "hall_of_fame",
    marquee: ["most_kills", "highest_adr", "highest_rating"],
    groups: [
      {
        label: "Fragging",
        keys: [
          "most_damage",
          "highest_kast",
          "highest_hs_percent",
          "highest_trade_percent",
          "most_trade_kills",
          "most_clutches_won",
          "highest_clutch",
          "most_opening_kills",
          "most_aces",
          "most_quad_kills",
          "most_assists",
        ],
      },
      {
        label: "Specialty kills",
        keys: ["most_wallbang_kills", "most_no_scope_kills", "most_knife_kills", "most_smoke_kills"],
      },
      {
        label: "Utility",
        keys: [
          "most_util_damage",
          "most_flash_assists",
          "most_enemies_flashed",
          "highest_flash_duration",
          "most_molotov_damage",
          "most_he_damage",
        ],
      },
      {
        label: "Support & economy",
        keys: ["most_weapons_dropped", "most_defuse_kits"],
      },
    ],
  },
  { section: "side_splits" },
  { section: "lowlights", tone: "negative" },
  { section: "streaks" },
  { section: "lifetime_totals" },
  { section: "inhouse_elo", tone: "accent", marquee: ["highest_peak_elo", "lowest_trough_elo"] },
];

const isClaimed = (rec) => {
  const h = rec?.holders?.[0];
  return !!h && Number(h.value) > 0;
};

export function Records() {
  const [search, setSearch] = useSearchParams();
  const maps = parseCsv(search.get("map"));
  const since = search.get("since") || null;
  const until = search.get("until") || null;
  const friends = parseCsv(search.get("friends"));

  const [source] = useMatchTypeFilter();
  const [seasonId] = useSeasonFilter();

  const q = useRecords({
    since,
    until,
    map: maps.length ? maps.join(",") : undefined,
    friends,
    match_type: source,
    season_id: seasonId ?? undefined,
  });

  const sections = q.data?.sections ?? [];
  const bySection = new Map(sections.map((s) => [s.key, s]));
  const blocks = LAYOUT.filter((b) => bySection.has(b.section)).map((b) => ({
    ...b,
    label: bySection.get(b.section).label,
    records: bySection.get(b.section).records,
  }));

  // Active section is URL-driven (?tab=) so a view is shareable; fall back to
  // the first available block when the param is missing or stale.
  const tabKeys = blocks.map((b) => b.section);
  const activeTab = tabKeys.includes(search.get("tab")) ? search.get("tab") : tabKeys[0];
  const activeBlock = blocks.find((b) => b.section === activeTab);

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

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <SectionHeader title="records" sub="hall of fame · single-match peaks & all-time extremes" />

      <Card
        style={{
          display: "grid",
          gridTemplateColumns: "auto auto 1fr auto",
          gap: 18,
          alignItems: "end",
          padding: "12px 16px",
        }}
      >
        <MapMultiSelect selected={maps} onChange={(v) => setParam("map", v)} />
        <div>
          <Eyebrow>window</Eyebrow>
          <DateRangePicker
            value={{ since, until }}
            onChange={({ since: s, until: u }) => {
              const sp = new URLSearchParams(search);
              if (s) sp.set("since", s);
              else sp.delete("since");
              if (u) sp.set("until", u);
              else sp.delete("until");
              setSearch(sp, { replace: true });
            }}
          />
        </div>
        <div />
        <FriendFilter selected={friends} onChange={(v) => setParam("friends", v)} />
      </Card>

      {q.isLoading && <Loading label="tallying records…" />}
      {q.isError && <ErrorBox error={q.error} />}
      {q.isSuccess && blocks.length === 0 && <EmptyState />}

      {blocks.length > 0 && <HoldersBand sections={sections} />}
      {blocks.length > 0 && (
        <TabStrip blocks={blocks} active={activeTab} onSelect={(s) => setParam("tab", s)} />
      )}

      {activeBlock && <Block key={activeBlock.section} block={activeBlock} />}
    </div>
  );
}

// --- Record Holders band ---------------------------------------------------

function HoldersBand({ sections }) {
  // Count #1 holders across all positive (non-lowlight) records — "holding"
  // a record means being its top entry with a non-zero value.
  const tally = new Map();
  for (const s of sections) {
    if (s.key === "lowlights") continue;
    for (const rec of s.records) {
      const h = rec.holders?.[0];
      if (!h || !(Number(h.value) > 0)) continue;
      const cur = tally.get(h.steam_id) ?? { ...h, count: 0 };
      cur.count += 1;
      tally.set(h.steam_id, cur);
    }
  }
  const holders = [...tally.values()].sort((a, b) => b.count - a.count).slice(0, 5);
  if (holders.length === 0) return null;
  const max = holders[0].count;

  return (
    <Card style={{ padding: 16, display: "flex", flexDirection: "column", gap: 12 }}>
      <Eyebrow>top 5 record holders</Eyebrow>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {holders.map((h, i) => (
          <Link
            key={h.steam_id}
            to={`/players/${h.steam_id}`}
            style={{
              display: "grid",
              gridTemplateColumns: "16px 26px 1fr auto",
              alignItems: "center",
              gap: 10,
              textDecoration: "none",
              borderBottom: "none",
              color: "inherit",
            }}
          >
            <span
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 12,
                color: i === 0 ? "var(--accent)" : "var(--fg-3)",
              }}
            >
              {i + 1}
            </span>
            <Avatar player={h} size={24} />
            <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
              <span
                style={{
                  fontSize: 13,
                  color: "var(--fg-1)",
                  whiteSpace: "nowrap",
                  flexShrink: 0,
                  maxWidth: 160,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                }}
              >
                {displayName(h)}
              </span>
              <span
                style={{
                  height: 6,
                  borderRadius: 3,
                  background: i === 0 ? "var(--accent)" : "var(--surface-3, var(--border-strong))",
                  width: `${Math.max(8, (h.count / max) * 100)}%`,
                  minWidth: 8,
                  transition: "width var(--dur-med) var(--ease-out)",
                }}
              />
            </div>
            <span
              style={{
                fontFamily: "var(--font-mono)",
                fontVariantNumeric: "tabular-nums",
                fontSize: 13,
                color: "var(--fg-1)",
                textAlign: "right",
              }}
            >
              {h.count}
            </span>
          </Link>
        ))}
      </div>
    </Card>
  );
}

// --- Section block ---------------------------------------------------------

function TabStrip({ blocks, active, onSelect }) {
  return (
    <div
      style={{
        display: "flex",
        gap: 4,
        borderBottom: "1px solid var(--border)",
        flexWrap: "wrap",
      }}
    >
      {blocks.map((b) => {
        const isActive = b.section === active;
        return (
          <button
            key={b.section}
            type="button"
            onClick={() => onSelect(b.section)}
            style={{
              padding: "10px 14px",
              background: "transparent",
              border: "none",
              borderBottom: "2px solid " + (isActive ? "var(--accent)" : "transparent"),
              marginBottom: -1,
              color: isActive ? "var(--fg-0)" : "var(--fg-3)",
              fontFamily: "var(--font-sans)",
              fontSize: 13,
              fontWeight: isActive ? 500 : 400,
              textTransform: "lowercase",
              cursor: "pointer",
              transition: "all var(--dur-fast) var(--ease-out)",
            }}
          >
            {b.label}
          </button>
        );
      })}
    </div>
  );
}

function Block({ block }) {
  const tone = block.tone ?? "default";
  const byKey = new Map(block.records.map((r) => [r.key, r]));
  const marqueeKeys = (block.marquee ?? []).filter((k) => isClaimed(byKey.get(k)));
  const marquee = marqueeKeys.map((k) => byKey.get(k));

  // Build the row groups. Hall-of-Fame-style blocks have explicit `groups`;
  // everything else is one unlabelled group of all non-marquee records (in
  // backend order). Any record not placed by an explicit group is swept into
  // a trailing "More" group so new backend records still surface.
  const usedKeys = new Set(marqueeKeys);
  let groups;
  if (block.groups) {
    groups = block.groups
      .map((g) => {
        const recs = g.keys.map((k) => byKey.get(k)).filter(Boolean);
        recs.forEach((r) => usedKeys.add(r.key));
        return { label: g.label, records: recs };
      })
      .filter((g) => g.records.length > 0);
    const leftover = block.records.filter((r) => !usedKeys.has(r.key));
    if (leftover.length) groups.push({ label: "More", records: leftover });
  } else {
    const rest = block.records.filter((r) => !usedKeys.has(r.key));
    groups = rest.length ? [{ label: null, records: rest }] : [];
  }

  return (
    <section style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {marquee.length > 0 && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))",
            gap: 12,
          }}
        >
          {marquee.map((rec) => (
            <MarqueeTile key={rec.key} record={rec} tone={tone} />
          ))}
        </div>
      )}

      {groups.map((g, gi) => (
        <div key={gi} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          {g.label && <Eyebrow>{g.label}</Eyebrow>}
          <Card padded={false} style={{ overflow: "hidden" }}>
            {g.records.map((rec, i) => (
              <RecordRow
                key={rec.key}
                record={rec}
                tone={tone}
                last={i === g.records.length - 1}
              />
            ))}
          </Card>
        </div>
      ))}
    </section>
  );
}

function valueColor(tone) {
  if (tone === "negative") return "var(--negative)";
  if (tone === "accent") return "var(--accent)";
  return "var(--fg-0)";
}

// Renders a holder's value string, prefixing the currency mark when the record
// is a money record (unit "coins") so prices match the rest of the app.
function RecordValue({ record, holder, coinSize }) {
  if (record.unit === "coins") {
    return (
      <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
        <Coin size={coinSize} />
        {holder.value_display}
      </span>
    );
  }
  return holder.value_display;
}

function MarqueeTile({ record, tone }) {
  const h = record.holders[0];
  return (
    <Card style={{ padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
      <Eyebrow>{record.label}</Eyebrow>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 28,
          fontWeight: 600,
          color: valueColor(tone),
          lineHeight: 1.05,
        }}
      >
        <RecordValue record={record} holder={h} coinSize={22} />
      </div>
      <HolderChip holder={h} />
    </Card>
  );
}

function RecordRow({ record, tone, last }) {
  const claimed = isClaimed(record);
  const h = record.holders?.[0];

  const rowStyle = {
    display: "flex",
    alignItems: "center",
    gap: 12,
    padding: "9px 14px",
    borderBottom: last ? "none" : "1px solid var(--border)",
  };

  const label = (
    <span style={{ flex: 1, minWidth: 0, fontSize: 13, color: "var(--fg-2)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
      {record.label}
    </span>
  );

  if (!claimed) {
    return (
      <div style={rowStyle}>
        {label}
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-4, var(--fg-3))", fontStyle: "italic" }}>
          unclaimed
        </span>
      </div>
    );
  }

  return (
    <RowShell holder={h} style={rowStyle}>
      {label}
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 14,
          fontWeight: 600,
          color: valueColor(tone),
          whiteSpace: "nowrap",
          flexShrink: 0,
        }}
      >
        <RecordValue record={record} holder={h} />
      </span>
      <HolderChip holder={h} compact />
    </RowShell>
  );
}

// Wraps a row in a Link to the match when the holder points at one;
// otherwise a plain div (aggregate records carry no match).
function RowShell({ holder, style, children }) {
  if (!holder.match_id) {
    return <div style={style}>{children}</div>;
  }
  return (
    <Link
      to={`/match/${holder.match_id}`}
      title={holder.played_at ? fmtDateTime(holder.played_at) : undefined}
      style={{ ...style, textDecoration: "none", color: "inherit", cursor: "pointer" }}
      onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
    >
      {children}
    </Link>
  );
}

// Avatar + name (+ map tag + chevron when there's a match). `muted` dims it
// for runner-up lines; `compact` shrinks the avatar.
function HolderChip({ holder, compact = false, muted = false }) {
  const name = displayName(holder);
  const alias = aliasTag(holder);
  const meta = holder.map ? mapMeta(holder.map) : null;
  const color = muted ? "var(--fg-3)" : "var(--fg-1)";

  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
      <Avatar player={holder} size={compact ? 20 : 24} />
      <span style={{ minWidth: 0 }}>
        <span
          style={{
            fontSize: 13,
            color,
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
            display: "block",
            maxWidth: compact ? 130 : 170,
          }}
        >
          {name}
        </span>
        {alias && !compact && (
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
            aka {alias}
          </span>
        )}
      </span>
      {meta && (
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: meta.color,
            textTransform: "lowercase",
            flexShrink: 0,
          }}
        >
          {meta.label}
        </span>
      )}
      {holder.match_id && (
        <span aria-hidden style={{ color: "var(--fg-3)", fontSize: 13, flexShrink: 0 }}>
          ›
        </span>
      )}
    </span>
  );
}

function EmptyState() {
  return (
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
      no records in this slice yet. widen the window or clear the filters.
    </div>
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
      }}
    >
      {children}
    </div>
  );
}

function parseCsv(raw) {
  if (!raw) return [];
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}
