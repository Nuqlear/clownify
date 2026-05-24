// Synergy — the pair-chemistry complement to records. Where records rank
// individual players, this ranks duos: who wins more when teamed up, who
// refrags for whom, and who keeps blinding / team-damaging a teammate.
//
// Page structure mirrors Records (filter strip + section tabs), but each
// record renders as a card listing its top-N *pairs* rather than a single
// holder — pair data is a mini-leaderboard, not one peak. A record is either
// symmetric ({A, B} — win rate, matches) or directional (A → B — A flashed B,
// A refragged for B); the backend `directional` flag picks the connector.
//
// Match-type + season come from the global topbar; map / window / friend
// filters live in-page (URL state in ?map / ?since / ?until / ?friends).

import { Link, useSearchParams } from "react-router-dom";

import { useSynergy } from "../api/queries.js";
import { useMatchTypeFilter } from "../hooks/useMatchTypeFilter.js";
import { useSeasonFilter } from "../hooks/useSeasonFilter.js";
import { DateRangePicker } from "../components/DateRangePicker.jsx";
import { FriendFilter } from "../components/FriendFilter.jsx";
import { MapMultiSelect } from "../components/MapMultiSelect.jsx";
import { Card } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { SectionHeader } from "../components/ui/SectionHeader.jsx";
import { ErrorBox, Loading } from "../components/Loading.jsx";
import { displayName } from "../lib/format.js";

// Per-section presentation. `marquee` lists records to feature first (accent
// rail); the rest follow in backend order. `tone` colours the values.
const LAYOUT = [
  { section: "duos", tone: "positive", marquee: ["best_win_rate", "most_assists"] },
  { section: "friendly_fire", tone: "negative", marquee: ["most_team_flashes", "most_teammate_blind_time"] },
];

export function Synergy() {
  const [search, setSearch] = useSearchParams();
  const maps = parseCsv(search.get("map"));
  const since = search.get("since") || null;
  const until = search.get("until") || null;
  const friends = parseCsv(search.get("friends"));

  const [source] = useMatchTypeFilter();
  const [seasonId] = useSeasonFilter();

  const q = useSynergy({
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
      <SectionHeader title="synergy" sub="who wins together — and who keeps flashing each other" />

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

      {q.isLoading && <Loading label="pairing players…" />}
      {q.isError && <ErrorBox error={q.error} />}
      {q.isSuccess && blocks.length === 0 && <EmptyState />}

      {blocks.length > 0 && (
        <TabStrip blocks={blocks} active={activeTab} onSelect={(s) => setParam("tab", s)} />
      )}

      {activeBlock && <Block key={activeBlock.section} block={activeBlock} />}
    </div>
  );
}

// --- Section block ---------------------------------------------------------

function TabStrip({ blocks, active, onSelect }) {
  return (
    <div style={{ display: "flex", gap: 4, borderBottom: "1px solid var(--border)", flexWrap: "wrap" }}>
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
  const marqueeKeys = (block.marquee ?? []).filter((k) => byKey.has(k));
  const rest = block.records.filter((r) => !marqueeKeys.includes(r.key));
  const ordered = [...marqueeKeys.map((k) => byKey.get(k)), ...rest];

  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "repeat(auto-fit, minmax(330px, 1fr))",
        gap: 12,
        alignItems: "start",
      }}
    >
      {ordered.map((rec) => (
        <RecordCard key={rec.key} record={rec} tone={tone} />
      ))}
    </div>
  );
}

function RecordCard({ record, tone }) {
  return (
    <Card padded={false} style={{ overflow: "hidden" }}>
      <div style={{ padding: "12px 14px 8px" }}>
        <Eyebrow>{record.label}</Eyebrow>
      </div>
      <div>
        {record.holders.map((h, i) => (
          <PairRow
            key={`${h.player_a.steam_id}-${h.player_b.steam_id}`}
            holder={h}
            record={record}
            tone={tone}
            last={i === record.holders.length - 1}
          />
        ))}
      </div>
    </Card>
  );
}

function valueColor(record, tone, value) {
  // Win-rate cards colour by the percentage itself; everything else takes the
  // section tone (duos = positive, friendly fire = negative).
  if (record.key.endsWith("win_rate")) {
    if (value >= 55) return "var(--positive)";
    if (value < 45) return "var(--negative)";
    return "var(--fg-1)";
  }
  if (tone === "negative") return "var(--negative)";
  if (tone === "positive") return "var(--positive)";
  return "var(--fg-0)";
}

function PairRow({ holder, record, tone, last }) {
  const color = valueColor(record, tone, holder.value);
  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "20px 1fr auto",
        alignItems: "center",
        gap: 10,
        padding: "8px 14px",
        borderTop: "1px solid var(--border)",
        borderBottom: last ? "none" : undefined,
      }}
    >
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          color: holder.rank === 1 ? "var(--accent)" : "var(--fg-3)",
          textAlign: "right",
        }}
      >
        {holder.rank}
      </span>

      <Pairing a={holder.player_a} b={holder.player_b} directional={record.directional} />

      <div style={{ textAlign: "right", whiteSpace: "nowrap" }}>
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontVariantNumeric: "tabular-nums",
            fontSize: 14,
            fontWeight: 600,
            color,
            lineHeight: 1.15,
          }}
        >
          {holder.value_display}
        </div>
        {holder.detail && (
          <div style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
            {holder.detail}
          </div>
        )}
      </div>
    </div>
  );
}

// Two player chips joined by "→" (A did it to B) or "+" (mutual pairing).
function Pairing({ a, b, directional }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
      <PlayerChip player={a} />
      <span
        aria-hidden
        style={{ color: "var(--fg-3)", fontSize: 13, flexShrink: 0, fontFamily: "var(--font-mono)" }}
        title={directional ? "did to" : "paired with"}
      >
        {directional ? "→" : "+"}
      </span>
      <PlayerChip player={b} />
    </div>
  );
}

function PlayerChip({ player }) {
  return (
    <Link
      to={`/players/${player.steam_id}`}
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        textDecoration: "none",
        color: "inherit",
        borderBottom: "none",
        minWidth: 0,
      }}
    >
      <Avatar player={player} size={20} />
      <span
        style={{
          fontSize: 12,
          color: "var(--fg-1)",
          whiteSpace: "nowrap",
          overflow: "hidden",
          textOverflow: "ellipsis",
          maxWidth: 96,
        }}
      >
        {displayName(player)}
      </span>
    </Link>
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
      no pairs in this slice yet. widen the window or clear the filters.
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
