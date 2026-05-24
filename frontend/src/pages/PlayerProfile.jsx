// Player profile — hero + time-window pills + aggregate stat strip +
// T/CT split + rating trend chart + per-map breakdown + personal bests +
// highlight tally + entry/trade/clutch block + top weapons + hit groups +
// recent matches + synergy + top highlights / lowlights.

import { useMemo } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { usePlayerProfile, usePlayerRatingHistory } from "../api/queries.js";
import { useMatchTypeFilter } from "../hooks/useMatchTypeFilter.js";
import { useSeasonFilter } from "../hooks/useSeasonFilter.js";
import { DateRangePicker } from "../components/DateRangePicker.jsx";
import { highlightMeta, polarityTone } from "../components/MatchCard.jsx";
import { useBadgeTypeLookup, useHighlightTypeLookup } from "../api/queries.js";
import { Card } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { Button } from "../components/ui/Button.jsx";
import { CsRatingBadge, InhouseRatingBadge, RatingDelta } from "../components/ui/CsRatingBadge.jsx";
import { Icon } from "../components/ui/Icon.jsx";
import { MapIcon } from "../components/ui/MapIcon.jsx";
import { Chip } from "../components/ui/Chip.jsx";
import { WeaponIcon } from "../components/ui/WeaponIcon.jsx";
import { Empty, ErrorBox, Loading } from "../components/Loading.jsx";
import { aliasTag, displayName, fmtNumber, fmtPercent, fmtRelativeTime } from "../lib/format.js";
import { SortHeader, useSort } from "./MatchDetail/_sort.jsx";

export function PlayerProfile() {
  const { steamId } = useParams();
  const [range, setRange] = useUrlDateRange();
  const [source] = useMatchTypeFilter();
  const [seasonId] = useSeasonFilter();
  // Premier matches have no season; pass the season filter only when the
  // active scope can include inhouse rows (mirrors Feed/Leaderboard).
  const seasonArg = source === "premier" ? undefined : seasonId ?? undefined;
  const q = usePlayerProfile(steamId, {
    ...range,
    match_type: source,
    season_id: seasonArg,
  });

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

      <Hero player={p} name={name} alias={alias} />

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

      <SideSplitStrip split={p.side_split} />

      <EntryTradeClutchRow data={p.entry_trade_clutch} />

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, alignItems: "start" }}>
        <TopWeaponsCard rows={p.top_weapons} />
        <HitGroupsCard rows={p.hit_groups} />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, alignItems: "start" }}>
        <PersonalBestsCard bests={p.personal_bests} />
        <HighlightTallyCard tally={p.highlight_tally} />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, alignItems: "start" }}>
        <TopHighlightsCard rows={p.top_highlights} title="top highlights" />
        <TopHighlightsCard rows={p.top_lowlights} title="top lowlights" />
      </div>

      <MapBreakdownCard rows={p.map_breakdown} />

      <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 16, alignItems: "start" }}>
        <RecentMatchesCard rows={p.recent_matches} />
        <SynergyCard rows={p.synergy} />
      </div>
    </div>
  );
}

// URL-backed date range for the player profile page.
//
// Encoding:
//   • bare URL (no since/until/range) → 30-day default
//   • ?range=all                      → explicit "all time" (both null)
//   • ?since=ISO[&until=ISO]          → custom or preset window with literal
//                                        ISO bounds (the recipient sees the
//                                        same window the sharer was viewing)
//
// The `range=all` sentinel exists because dropping all params would re-trigger
// the 30-day default on refresh, making "all time" un-persistable otherwise.
function useUrlDateRange() {
  const [search, setSearch] = useSearchParams();
  const explicit = search.get("range") === "all";
  const since = search.get("since");
  const until = search.get("until");

  // Stable default: computed once per mount. Recomputing on every render
  // produced a fresh ISO timestamp (millisecond drift) which churned the
  // query key and re-fetched the profile in a loop.
  const defaultSince = useMemo(
    () => new Date(Date.now() - 30 * 24 * 3600 * 1000).toISOString(),
    [],
  );

  const range = useMemo(() => {
    if (explicit) return { since: null, until: null };
    if (since || until) return { since: since || null, until: until || null };
    return { since: defaultSince, until: null };
  }, [explicit, since, until, defaultSince]);

  const setRange = ({ since: nextSince, until: nextUntil }) => {
    const sp = new URLSearchParams(search);
    sp.delete("range");
    sp.delete("since");
    sp.delete("until");
    if (!nextSince && !nextUntil) {
      sp.set("range", "all");
    } else {
      if (nextSince) sp.set("since", nextSince);
      if (nextUntil) sp.set("until", nextUntil);
    }
    setSearch(sp, { replace: true });
  };

  return [range, setRange];
}

// Title-case fallback for when the badge registry hasn't loaded yet (or
// when the backend has added a new badge that the cached registry response
// doesn't include). Capitalises each word so "money_burner" → "Money
// Burner" instead of "money burner". The real label from the registry takes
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


function Hero({ player: p, name, alias }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 24, flexWrap: "wrap" }}>
      <a
        href={`https://steamcommunity.com/profiles/${p.steam_id}`}
        target="_blank"
        rel="noreferrer"
        title="open steam profile"
        style={{ display: "inline-flex", borderBottom: "none" }}
      >
        <Avatar player={p} size={88} style={{ borderRadius: 6 }} />
      </a>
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
      <HeroRatings player={p} />
    </div>
  );
}

function HeroRatings({ player: p }) {
  // Both badges always render so the hero shape stays consistent across
  // players (with/without history) and across match-type scopes — the
  // inhouse badge falls back to a "—" placeholder when there's no
  // history yet for the active season.
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 10 }}>
      <CsRatingBadge
        rating={p.premier_rank_current}
        size="lg"
        title="latest known Premier Rating — predicted post-match value of the most recent Premier match"
      />
      <HeroInhouseRating steamId={p.steam_id} />
    </div>
  );
}

function HeroInhouseRating({ steamId }) {
  const [seasonId] = useSeasonFilter();
  const history = usePlayerRatingHistory(steamId, {
    season_id: seasonId ?? undefined,
  });
  const items = history.data?.items ?? [];
  const current = items.length > 0 ? items[items.length - 1].rating_after : null;
  return (
    <InhouseRatingBadge
      rating={current}
      size="lg"
      title="inhouse rating — current value for the season selected in the topbar"
    />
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
      label: "hltv 2.1",
      value: fmtNumber(stats.rating_hltv, 2),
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
      label: "util / r",
      value: fmtNumber(stats.util_damage_per_round, 1),
      sub: "nade dmg",
    },
    {
      label: "flashes / r",
      value: fmtNumber(stats.enemies_flashed_per_round, 2),
      sub: "enemies blinded",
    },
    {
      label: "clutches",
      value:
        stats.clutches_won != null
          ? stats.clutches_attempted != null
            ? `${stats.clutches_won}/${stats.clutches_attempted}`
            : String(stats.clutches_won)
          : "—",
      sub:
        stats.clutches_won != null && stats.clutches_attempted
          ? `${Math.round((stats.clutches_won / stats.clutches_attempted) * 100)}% won`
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

const MAP_BREAKDOWN_COLUMNS = [
  { key: "map", label: "map", align: "left", valueOf: (r) => r.map },
  { key: "matches_played", label: "played", align: "right", valueOf: (r) => r.matches_played ?? 0 },
  { key: "win_percent", label: "win %", align: "right", valueOf: (r) => r.win_percent },
  { key: "rating_hltv", label: "hltv", align: "right", valueOf: (r) => r.rating_hltv },
  { key: "adr", label: "adr", align: "right", valueOf: (r) => r.adr },
  { key: "headshot_percent", label: "hs %", align: "right", valueOf: (r) => r.headshot_percent },
  { key: "util_damage_per_round", label: "util/r", align: "right", title: "Utility damage per round", valueOf: (r) => r.util_damage_per_round },
  { key: "enemies_flashed_per_round", label: "flsh/r", align: "right", title: "Enemies flashed per round", valueOf: (r) => r.enemies_flashed_per_round },
  { key: "opening_duel_wins", label: "od w/a", align: "right", title: "Opening duel wins / attempts", valueOf: (r) => r.opening_duel_wins },
  { key: "t_win_percent", label: "t win", align: "right", title: "T-side win percent", valueOf: (r) => r.t_win_percent },
  { key: "ct_win_percent", label: "ct win", align: "right", title: "CT-side win percent", valueOf: (r) => r.ct_win_percent },
];

function MapBreakdownCard({ rows }) {
  const sort = useSort({ key: "matches_played", direction: "desc", paramKey: "map_sort" });
  const sorted = useMemo(
    () => sort.apply(rows ?? [], MAP_BREAKDOWN_COLUMNS),
    [rows, sort.key, sort.direction],
  );
  return (
    <Card padded={false}>
      <SectionLabel>per-map breakdown</SectionLabel>
      {!rows || rows.length === 0 ? (
        <div style={{ padding: 20 }}>
          <Empty>no map breakdown in this window.</Empty>
        </div>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                {MAP_BREAKDOWN_COLUMNS.map((col) => (
                  <SortHeader key={col.key} column={col} sort={sort} align={col.align} />
                ))}
              </tr>
            </thead>
            <tbody>
              {sorted.map((r, i) => {
                const last = i === sorted.length - 1;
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
                const openingDuels = r.opening_duel_attempts == null
                  ? "—"
                  : `${r.opening_duel_wins ?? 0}/${r.opening_duel_attempts}`;
                return (
                  <tr key={r.map}>
                    <td style={{ padding: "8px 12px", fontSize: 13, color: "var(--fg-1)", borderBottom: bottom }}>
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                        <MapIcon map={r.map} size={20} title={r.map} />
                        {prettyMap(r.map)}
                      </span>
                    </td>
                    <td style={cell12(bottom, "var(--fg-2)")}>{r.matches_played ?? "—"}</td>
                    <td style={cell12(bottom, winColor)}>{fmtPercent(r.win_percent, 0)}</td>
                    <td style={cell12(bottom, ratingColor)}>{fmtNumber(r.rating_hltv, 2)}</td>
                    <td style={cell12(bottom)}>{fmtNumber(r.adr, 0)}</td>
                    <td style={cell12(bottom)}>{fmtPercent(r.headshot_percent, 0)}</td>
                    <td style={cell12(bottom)}>{fmtNumber(r.util_damage_per_round, 0)}</td>
                    <td style={cell12(bottom)}>{fmtNumber(r.enemies_flashed_per_round, 1)}</td>
                    <td style={cell12(bottom)}>{openingDuels}</td>
                    <td style={cell12(bottom)}>{fmtPercent(r.t_win_percent, 0)}</td>
                    <td style={cell12(bottom)}>{fmtPercent(r.ct_win_percent, 0)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function RecentMatchesCard({ rows }) {
  return (
    <Card padded={false}>
      <SectionLabel>{rows?.length ? `${rows.length} recent matches` : "recent matches"}</SectionLabel>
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
        gridTemplateColumns: "60px 1fr 110px 80px 120px 90px 16px",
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
      {m.match_type === "inhouse" ? (
        <InhouseRatingCell row={m} />
      ) : (
        <PremierRatingCell row={m} />
      )}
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

function InhouseRatingCell({ row }) {
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        fontVariantNumeric: "tabular-nums",
      }}
      title="Inhouse rating entering this match (Δ applied by this match)"
    >
      <InhouseRatingBadge rating={row.inhouse_rating_before} />
      <RatingDelta delta={row.inhouse_rating_delta} />
    </div>
  );
}

function PremierRatingCell({ row }) {
  const after = row.premier_rank_after ?? row.premier_rank_before;
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        fontVariantNumeric: "tabular-nums",
      }}
      title={
        row.premier_rank_after != null
          ? "Premier Rating after this match (Δ from before)"
          : "Premier Rating entering this match"
      }
    >
      <CsRatingBadge rating={after} />
      <RatingDelta delta={row.premier_rank_delta} />
    </div>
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
      to={`/match/${h.match_id}/highlights?highlight=${h.id}`}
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

function TopHighlightsCard({ rows, title }) {
  if (!rows || rows.length === 0) {
    return (
      <Card padded={false}>
        <SectionLabel>{title}</SectionLabel>
        <div style={{ padding: 20 }}>
          <Empty>nothing here yet.</Empty>
        </div>
      </Card>
    );
  }
  return (
    <Card padded={false}>
      <SectionLabel>{title}</SectionLabel>
      <div style={{ borderTop: "1px solid var(--border)" }}>
        {rows.map((h, i) => (
          <HighlightRow key={h.id} h={h} last={i === rows.length - 1} />
        ))}
      </div>
    </Card>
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

function SideSplitStrip({ split }) {
  // Renders one strip with two halves (T-SIDE / CT-SIDE). When per-side
  // data hasn't been computed yet (legacy matches in the window), the
  // card still renders so the section is visible but every cell shows
  // em-dashes — making it obvious which matches need a re-parse.
  const t = split?.t ?? null;
  const ct = split?.ct ?? null;
  const items = [
    { label: "win %", t: t ? fmtPercent(t.win_percent, 0) : "—", ct: ct ? fmtPercent(ct.win_percent, 0) : "—" },
    { label: "hltv 2.1", t: t ? fmtNumber(t.rating_hltv, 2) : "—", ct: ct ? fmtNumber(ct.rating_hltv, 2) : "—" },
    { label: "adr", t: t ? fmtNumber(t.adr, 0) : "—", ct: ct ? fmtNumber(ct.adr, 0) : "—" },
    { label: "k/d", t: t ? fmtNumber(t.kd_ratio, 2) : "—", ct: ct ? fmtNumber(ct.kd_ratio, 2) : "—" },
    { label: "opening k", t: t ? String(t.opening_kills ?? 0) : "—", ct: ct ? String(ct.opening_kills ?? 0) : "—" },
    { label: "rounds", t: t ? String(t.rounds ?? 0) : "—", ct: ct ? String(ct.rounds ?? 0) : "—" },
  ];
  return (
    <Card padded={false}>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr" }}>
        <SideStripHalf label="T-SIDE" items={items.map((it) => ({ label: it.label, value: it.t }))} accent="var(--t-side, #f3b46e)" />
        <SideStripHalf label="CT-SIDE" items={items.map((it) => ({ label: it.label, value: it.ct }))} accent="var(--ct-side, #6ea6f3)" borderLeft />
      </div>
    </Card>
  );
}

function SideStripHalf({ label, items, accent, borderLeft = false }) {
  return (
    <div
      style={{
        padding: "14px 18px",
        borderLeft: borderLeft ? "1px solid var(--border)" : "none",
        display: "flex",
        flexDirection: "column",
        gap: 10,
      }}
    >
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: accent,
          textTransform: "uppercase",
          letterSpacing: "0.12em",
          fontWeight: 600,
        }}
      >
        {label}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${items.length}, 1fr)`, gap: 4 }}>
        {items.map((it) => (
          <div key={it.label} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
            <span
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 9,
                color: "var(--fg-3)",
                textTransform: "uppercase",
                letterSpacing: "0.08em",
              }}
            >
              {it.label}
            </span>
            <span
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 18,
                fontWeight: 500,
                fontVariantNumeric: "tabular-nums",
                color: "var(--fg-0)",
                lineHeight: 1,
              }}
            >
              {it.value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function PersonalBestsCard({ bests }) {
  const rows = bests?.rows ?? [];
  if (rows.length === 0) {
    return (
      <Card padded={false}>
        <SectionLabel>personal bests</SectionLabel>
        <div style={{ padding: 20 }}>
          <Empty>no matches in this window yet.</Empty>
        </div>
      </Card>
    );
  }
  return (
    <Card padded={false}>
      <SectionLabel>personal bests</SectionLabel>
      <div>
        {rows.map((row, i) => {
          const last = i === rows.length - 1;
          const hasMatch = !!row.match_id;
          const baseStyle = {
            display: "grid",
            gridTemplateColumns: "1fr auto auto",
            alignItems: "center",
            gap: 12,
            padding: "10px 18px",
            borderBottom: last ? "none" : "1px solid var(--border)",
            textDecoration: "none",
            color: "inherit",
            transition: "background var(--dur-fast)",
          };
          const label = (
            <span style={{ fontSize: 13, color: "var(--fg-1)" }}>{row.label}</span>
          );
          const value = (
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 8,
                fontFamily: "var(--font-mono)",
                fontSize: 14,
                fontVariantNumeric: "tabular-nums",
                color: "var(--fg-0)",
                whiteSpace: "nowrap",
                justifyContent: "flex-end",
              }}
            >
              {row.value_display ?? "—"}
              {row.weapon && <WeaponIcon weapon={row.weapon} size={18} title={row.weapon} />}
            </span>
          );
          const meta = row.map || row.played_at ? (
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                fontFamily: "var(--font-mono)",
                fontSize: 10,
                color: "var(--fg-3)",
                textTransform: "lowercase",
                minWidth: 140,
                justifyContent: "flex-end",
              }}
            >
              <span style={{ color: "var(--fg-3)", marginRight: 2 }}>·</span>
              {row.map && <MapIcon map={row.map} size={16} title={row.map} />}
              {row.map && <span>{prettyMap(row.map)}</span>}
              {row.played_at && (
                <span style={{ marginLeft: 4 }}>· {fmtRelativeTime(row.played_at)}</span>
              )}
            </span>
          ) : null;
          if (!hasMatch) {
            return (
              <div key={row.key} style={baseStyle}>
                {label}
                {value}
                {meta}
              </div>
            );
          }
          return (
            <Link
              key={row.key}
              to={`/match/${row.match_id}`}
              style={baseStyle}
              onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
              onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
            >
              {label}
              {value}
              {meta}
            </Link>
          );
        })}
      </div>
    </Card>
  );
}

function HighlightTallyCard({ tally }) {
  const types = useHighlightTypeLookup();
  const positives = tally?.positive ?? [];
  const lowlights = tally?.lowlight ?? [];
  const ratio = tally?.polarity_ratio;
  const positiveTotal = tally?.positive_total ?? 0;
  const lowlightTotal = tally?.lowlight_total ?? 0;
  if (positives.length === 0 && lowlights.length === 0) {
    return (
      <Card padded={false}>
        <SectionLabel>highlight tally</SectionLabel>
        <div style={{ padding: 20 }}>
          <Empty>no highlights yet.</Empty>
        </div>
      </Card>
    );
  }
  return (
    <Card padded={false}>
      <SectionLabel>highlight tally</SectionLabel>
      <div style={{ padding: "12px 18px", fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-2)", borderBottom: "1px solid var(--border)" }}>
        <span style={{ color: "var(--positive)" }}>{positiveTotal} ↑</span>
        <span style={{ color: "var(--fg-3)" }}> · </span>
        <span style={{ color: "var(--negative)" }}>{lowlightTotal} ↓</span>
        {ratio != null && (
          <>
            <span style={{ color: "var(--fg-3)" }}> · </span>
            <span style={{ color: "var(--fg-1)" }}>ratio {ratio.toFixed(1)}</span>
          </>
        )}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr" }}>
        <TallyColumn rows={positives} types={types} tone="positive" empty="no positives." />
        <TallyColumn rows={lowlights} types={types} tone="lowlight" empty="no lowlights." borderLeft />
      </div>
    </Card>
  );
}

function TallyColumn({ rows, types, tone, empty, borderLeft = false }) {
  return (
    <div style={{ borderLeft: borderLeft ? "1px solid var(--border)" : "none" }}>
      {rows.length === 0 ? (
        <div style={{ padding: 16 }}>
          <Empty>{empty}</Empty>
        </div>
      ) : (
        rows.map((row, i) => {
          const meta = highlightMeta(types, row.type);
          const label = meta.label ?? row.label ?? row.type;
          const color = tone === "lowlight" ? "var(--negative)" : "var(--positive)";
          return (
            <div
              key={row.type}
              style={{
                display: "grid",
                gridTemplateColumns: "1fr auto",
                gap: 8,
                padding: "8px 14px",
                borderBottom: i === rows.length - 1 ? "none" : "1px solid var(--border)",
              }}
            >
              <span style={{ fontSize: 12, color: "var(--fg-1)" }}>{label}</span>
              <span
                style={{
                  fontFamily: "var(--font-mono)",
                  fontSize: 12,
                  fontVariantNumeric: "tabular-nums",
                  color,
                }}
              >
                ×{row.count}
              </span>
            </div>
          );
        })
      )}
    </div>
  );
}

function EntryTradeClutchRow({ data }) {
  if (!data) return null;
  return (
    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 16, alignItems: "start" }}>
      <EntryCard data={data} />
      <TradeCard data={data} />
      <ClutchGridCard rows={data.clutch_grid ?? []} />
    </div>
  );
}

function StatRow({ label, value, sub }) {
  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "1fr auto",
        alignItems: "baseline",
        padding: "10px 18px",
        borderTop: "1px solid var(--border)",
        gap: 12,
      }}
    >
      <span style={{ fontSize: 12, color: "var(--fg-2)" }}>{label}</span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 14,
          fontVariantNumeric: "tabular-nums",
          color: "var(--fg-0)",
          textAlign: "right",
        }}
      >
        {value}
        {sub && (
          <span style={{ color: "var(--fg-3)", fontSize: 10, marginLeft: 6 }}>{sub}</span>
        )}
      </span>
    </div>
  );
}

function EntryCard({ data }) {
  return (
    <Card padded={false}>
      <SectionLabel>entry</SectionLabel>
      <StatRow label="opening kills" value={data.opening_kills ?? 0} />
      <StatRow label="opening deaths" value={data.opening_deaths ?? 0} />
      <StatRow
        label="duel win rate"
        value={fmtPercent(data.opening_duel_win_percent, 1)}
        sub={data.opening_duel_attempts ? `${data.opening_duel_wins ?? 0}/${data.opening_duel_attempts}` : null}
      />
      <StatRow
        label="entry → round win"
        value={fmtPercent(data.entry_to_round_win_percent, 1)}
      />
    </Card>
  );
}

function TradeCard({ data }) {
  return (
    <Card padded={false}>
      <SectionLabel>trades</SectionLabel>
      <StatRow label="trade kills" value={data.trade_kills ?? 0} />
      <StatRow label="trade deaths" value={data.trade_deaths ?? 0} />
      <StatRow label="trade-converter" value={fmtPercent(data.trade_converter_percent, 1)} />
      <StatRow label="got-traded" value={fmtPercent(data.got_traded_percent, 1)} />
    </Card>
  );
}

// Each bucket counts rounds where you became your team's sole survivor with
// N enemies still alive — bucketed by N. We tag the FIRST 1vN entry per
// round (HLTV convention), so a 1v3 you grind down to 1v1 and win still
// counts as a 1v3. The 1v1 bucket would only fire if a round reached
// exactly 1v1 as the FIRST 1vN state, which essentially never happens —
// so we hide it from the display.
const CLUTCH_HEADER_TOOLTIP =
  "Each bucket counts rounds where you became your team's sole survivor against that many enemies. " +
  "Buckets reflect the FIRST 1vN entry per round (HLTV convention).";

function ClutchGridCard({ rows }) {
  const displayRows = (rows ?? []).filter((r) => r.bucket !== "1v1");
  if (displayRows.length === 0) {
    return (
      <Card padded={false}>
        <SectionLabel>clutches</SectionLabel>
        <div style={{ padding: 20 }}>
          <Empty>no clutch attempts yet.</Empty>
        </div>
      </Card>
    );
  }
  const totalWon = displayRows.reduce((acc, r) => acc + (r.won ?? 0), 0);
  const totalAtt = displayRows.reduce((acc, r) => acc + (r.attempted ?? 0), 0);
  const combined = totalAtt ? (totalWon / totalAtt) * 100 : null;
  return (
    <Card padded={false}>
      <SectionLabel>clutches</SectionLabel>
      <div style={{ padding: "10px 18px", borderBottom: "1px solid var(--border)", display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <span style={{ fontSize: 12, color: "var(--fg-2)" }}>combined</span>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 14, fontVariantNumeric: "tabular-nums", color: "var(--fg-0)" }}>
          {totalWon}/{totalAtt}{" "}
          <span style={{ color: "var(--fg-3)", fontSize: 11 }}>{combined != null ? `${combined.toFixed(0)}%` : "—"}</span>
        </span>
      </div>
      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            {["bucket", "won", "att", "win %"].map((h, i) => (
              <th
                key={h}
                title={i === 0 ? CLUTCH_HEADER_TOOLTIP : undefined}
                style={{
                  textAlign: i === 0 ? "left" : "right",
                  padding: "6px 14px",
                  fontFamily: "var(--font-mono)",
                  fontSize: 10,
                  color: "var(--fg-3)",
                  textTransform: "uppercase",
                  letterSpacing: "0.08em",
                  fontWeight: 500,
                  borderBottom: "1px solid var(--border)",
                  cursor: i === 0 ? "help" : undefined,
                }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {displayRows.map((r, i) => {
            const bottom = i === displayRows.length - 1 ? "none" : "1px solid var(--border)";
            return (
              <tr key={r.bucket}>
                <td style={{ padding: "6px 14px", fontSize: 12, color: "var(--fg-1)", borderBottom: bottom, fontFamily: "var(--font-mono)" }}>
                  {r.bucket}
                </td>
                <td style={cell12(bottom)}>{r.won ?? 0}</td>
                <td style={cell12(bottom)}>{r.attempted ?? 0}</td>
                <td style={cell12(bottom)}>{fmtPercent(r.win_percent, 0)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Card>
  );
}

function TopWeaponsCard({ rows }) {
  if (!rows || rows.length === 0) {
    return (
      <Card padded={false}>
        <SectionLabel>top weapons</SectionLabel>
        <div style={{ padding: 20 }}>
          <Empty>no weapon kills in this window.</Empty>
        </div>
      </Card>
    );
  }
  return (
    <Card padded={false}>
      <SectionLabel>top weapons</SectionLabel>
      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            {["weapon", "kills", "hs %", "avg dmg"].map((h, i) => (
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
            const bottom = i === rows.length - 1 ? "none" : "1px solid var(--border)";
            return (
              <tr key={r.weapon}>
                <td style={{ padding: "8px 14px", fontSize: 13, color: "var(--fg-1)", borderBottom: bottom }}>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                    <WeaponIcon weapon={r.weapon} size={20} title={r.weapon} />
                    <span style={{ fontFamily: "var(--font-mono)", fontSize: 12 }}>{r.weapon}</span>
                  </span>
                </td>
                <td style={cell12(bottom)}>{r.kills}</td>
                <td style={cell12(bottom)}>{fmtPercent(r.hs_percent, 0)}</td>
                <td style={cell12(bottom)}>{fmtNumber(r.avg_damage, 0)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Card>
  );
}

function HitGroupsCard({ rows }) {
  if (!rows || rows.length === 0) {
    return (
      <Card padded={false}>
        <SectionLabel>hit groups</SectionLabel>
        <div style={{ padding: 20 }}>
          <Empty>no damage rows in this window.</Empty>
        </div>
      </Card>
    );
  }
  // Render as a stacked horizontal bar plus a legend underneath.
  const palette = {
    head: "var(--positive)",
    chest: "#7eb6e6",
    stomach: "#e6b56e",
    arms: "#a586c4",
    legs: "#79b1a0",
  };
  return (
    <Card padded={false}>
      <SectionLabel>hit groups</SectionLabel>
      <div style={{ padding: "16px 18px" }}>
        <div
          style={{
            display: "flex",
            width: "100%",
            height: 14,
            borderRadius: 4,
            overflow: "hidden",
            background: "var(--surface-3)",
            marginBottom: 12,
          }}
        >
          {rows.map((r) => (
            <div
              key={r.group}
              title={`${r.group}: ${fmtPercent(r.percent, 1)}`}
              style={{
                width: `${r.percent ?? 0}%`,
                background: palette[r.group] ?? "var(--fg-2)",
              }}
            />
          ))}
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "6px 16px" }}>
          {rows.map((r) => (
            <div key={r.group} style={{ display: "flex", alignItems: "center", gap: 8, fontFamily: "var(--font-mono)", fontSize: 11 }}>
              <span
                style={{
                  width: 10,
                  height: 10,
                  borderRadius: 2,
                  background: palette[r.group] ?? "var(--fg-2)",
                }}
              />
              <span style={{ color: "var(--fg-2)", textTransform: "uppercase", letterSpacing: "0.06em" }}>{r.group}</span>
              <span style={{ color: "var(--fg-3)", marginLeft: "auto" }}>
                {r.damage} <span style={{ marginLeft: 6 }}>{fmtPercent(r.percent, 0)}</span>
              </span>
            </div>
          ))}
        </div>
      </div>
    </Card>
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
