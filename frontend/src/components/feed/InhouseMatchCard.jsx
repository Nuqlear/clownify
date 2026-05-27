// Inhouse match feed card — team-vs-team layout with both rosters at
// equal weight (design D14).
//
// Unlike the Premier card we do NOT pick a "your team" perspective —
// both teams are first-class. Team labels are synthesized at render
// time ("Team A" / "Team B"); the backend doesn't store names.

import { Link } from "react-router-dom";
import { Card } from "../ui/Card.jsx";
import { Chip } from "../ui/Chip.jsx";
import { Icon } from "../ui/Icon.jsx";
import { MapIcon } from "../ui/MapIcon.jsx";
import { InhouseRatingBadge, RatingDelta } from "../ui/CsRatingBadge.jsx";
import { PlayerName } from "../PlayerName.jsx";
import { AwardBadge } from "../match/AwardBadge.jsx";
import {
  highlightMeta,
  polarityTone,
  prettyHighlightType,
} from "../MatchCard.jsx";
import { useHighlightTypeLookup } from "../../api/queries.js";
import { SortHeader, useSort } from "../../pages/MatchDetail/_sort.jsx";
import { fmtNumber, fmtRelativeTime } from "../../lib/format.js";
import { mapMeta } from "../../lib/maps.js";

// Compact header style so the shared SortHeader matches the tight feed-card
// table (the page-level default padding would squish the narrow stat columns).
const HEADER_STYLE = { padding: "4px 8px", fontSize: 10, letterSpacing: "0.06em" };

function scoreLabel(status, a, b) {
  if (status === "complete" && a != null && b != null) return `${a}–${b}`;
  if (status === "cancelled") return "cancelled";
  if (status === "live") return "in progress";
  if (status === "pending") return "starting up";
  return "awaiting parse";
}

function chipTone(status, teamAScore, teamBScore) {
  if (status === "live") return "neutral";
  if (status === "cancelled") return "loss";
  // For complete matches, both teams are first-class — no friend
  // perspective. Use a neutral chip with the literal score so neither
  // side is rendered as the winning team's "tone".
  return teamAScore != null && teamBScore != null ? "neutral" : "neutral";
}

export function InhouseMatchCard({ item }) {
  const p = item.payload;
  const types = useHighlightTypeLookup();
  const teasers = (p.highlights ?? []).slice(0, 2);
  const remaining = Math.max(0, (p.highlight_count ?? p.highlights?.length ?? 0) - teasers.length);

  // Pick the column set ONCE per card so Team 1 + Team 2 always render
  // the same columns. The per-team RosterTable used to choose its own,
  // which made a solo-tested lobby show post-match columns on the
  // team that played and pre-match columns on the empty side.
  const anyHasResults = [...(p.team_a ?? []), ...(p.team_b ?? [])].some(
    (pl) => pl.kills != null,
  );
  const columns = anyHasResults
    ? [playerColumn(p.awards), ...RESULT_REST]
    : [playerColumn(p.awards), ...PREVIEW_REST];
  // Default sort mirrors the canonical roster view: best player on top.
  const defaultSort = anyHasResults
    ? { key: "rating_hltv", direction: "desc" }
    : { key: "ihr", direction: "desc" };

  // Route gating: link to the lobby for live/cancelled (so selected
  // players can grab connect-string); link to the match detail page
  // for complete matches.
  const headerHref =
    p.match_id ? `/match/${p.match_id}` : `/inhouse/lobbies/${p.lobby_id}`;

  return (
    <Card padded={false}>
      <Link
        to={headerHref}
        style={{
          display: "grid",
          gridTemplateColumns: "auto auto 1fr auto",
          alignItems: "center",
          gap: 14,
          padding: "12px 18px",
          borderBottom: "1px solid var(--border)",
          textDecoration: "none",
          color: "inherit",
        }}
        onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
        onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
      >
        <MapTile map={p.map} />
        <Chip tone={chipTone(p.status, p.team_a_score, p.team_b_score)}>
          {scoreLabel(p.status, p.team_a_score, p.team_b_score)}
        </Chip>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
          inhouse · {fmtRelativeTime(p.played_at)}
        </span>
        <Icon name="chevronR" size={14} style={{ color: "var(--fg-3)" }} />
      </Link>

      <div
        style={{
          padding: "10px 0",
          display: "grid",
          gridTemplateColumns: "1fr auto 1fr",
          alignItems: "stretch",
          gap: 0,
        }}
      >
        <RosterTable
          label="Team 1"
          players={p.team_a}
          score={p.team_a_score}
          columns={columns}
          defaultSort={defaultSort}
        />
        <div
          aria-hidden
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            color: "var(--fg-3)",
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            padding: "0 8px",
          }}
        >
          vs
        </div>
        <RosterTable
          label="Team 2"
          players={p.team_b}
          score={p.team_b_score}
          columns={columns}
          defaultSort={defaultSort}
        />
      </div>

      {teasers.length > 0 && (
        <HighlightFooter teasers={teasers} remaining={remaining} types={types} />
      )}
    </Card>
  );
}

function MapTile({ map }) {
  const meta = mapMeta(map);
  return (
    <div
      title={meta.label}
      style={{
        width: 56,
        height: 32,
        borderRadius: "var(--radius-sm)",
        background: "var(--surface-2)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <MapIcon map={map} size={28} title={meta.label} />
    </div>
  );
}

// Per-team roster table. Column set depends on whether post-match stats
// are available for any player on the team — if so, we show the K/D /
// ADR / HLTV "results" view; otherwise we show the pre-match roster
// preview (PR / IHR / matches / win%) so pending and live lobbies
// surface meaningful info instead of a row of "—"s.
//
// Markup matches the LobbyDetail page's table style (compact <table>
// with tabular-nums cells) so the feed card visually rhymes with the
// canonical roster view a click away.
function RosterTable({ label, players, score, columns, defaultSort }) {
  // Each team table sorts independently (local state — the feed can show
  // many cards, so URL-backed sort would collide across them).
  const sort = useSort(defaultSort);
  const rows = sort.apply(players, columns);
  return (
    <div style={{ padding: "0 14px", minWidth: 0 }}>
      <div
        style={{
          display: "flex",
          alignItems: "baseline",
          justifyContent: "space-between",
          gap: 8,
          padding: "0 4px 6px",
        }}
      >
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-2)",
            fontWeight: 600,
          }}
        >
          {label}
        </span>
        {score != null && (
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 16,
              fontVariantNumeric: "tabular-nums",
              color: "var(--fg-1)",
            }}
          >
            {score}
          </span>
        )}
      </div>
      <table
        style={{
          width: "100%",
          borderCollapse: "collapse",
          tableLayout: "fixed",
        }}
      >
        <colgroup>
          {columns.map((c) => (
            <col key={c.key} style={c.width ? { width: c.width } : undefined} />
          ))}
        </colgroup>
        <thead>
          <tr>
            {columns.map((c) => (
              <SortHeader
                key={c.key}
                column={c}
                sort={sort}
                align={c.align === "left" ? "left" : "right"}
                style={HEADER_STYLE}
              />
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((pl, i) => {
            const last = i === rows.length - 1;
            const bb = last ? "none" : "1px solid var(--border)";
            return (
              <tr key={pl.steam_id}>
                {columns.map((c) => (
                  <td
                    key={c.key}
                    style={c.align === "left" ? cell(bb) : cellMono(bb)}
                  >
                    {c.fmt(pl)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const playerSortKey = (p) => (p.display_name || p.alias || "").toLowerCase();

// Player column with inline clown / mvp award badges. Awards are derived
// server-side (payload.awards) so this is just a steam_id match; built per
// card so the closure captures the winners. Null awards (live / pending, or
// an as-yet-undecided vote) → no badge rendered.
function playerColumn(awards) {
  const mvpId = awards?.mvp_steam_id ?? null;
  const clownId = awards?.clown_steam_id ?? null;
  return {
    key: "player",
    label: "player",
    align: "left",
    title: "match player",
    valueOf: playerSortKey,
    fmt: (p) => (
      <span style={{ display: "inline-flex", alignItems: "center", gap: 5, minWidth: 0 }}>
        <PlayerCell player={p} />
        {p.steam_id === mvpId && <AwardBadge kind="mvp" compact />}
        {p.steam_id === clownId && <AwardBadge kind="clown" compact />}
      </span>
    ),
  };
}

const PREVIEW_REST = [
  {
    key: "ihr",
    label: "IHR",
    width: 64,
    title: "current inhouse rating (this season)",
    valueOf: (p) => p.rating ?? -1,
    fmt: (p) => <InhouseRatingBadge rating={p.rating} />,
  },
  {
    key: "matches",
    label: "M",
    width: 36,
    title: "lifetime inhouse matches",
    valueOf: (p) => p.inhouse_matches_count ?? 0,
    fmt: (p) => p.inhouse_matches_count ?? 0,
  },
  {
    key: "winrate",
    label: "W%",
    width: 44,
    title: "lifetime inhouse win rate (ties excluded)",
    valueOf: (p) => p.inhouse_winrate ?? -1,
    fmt: (p) => (p.inhouse_winrate == null ? "—" : `${Math.round(p.inhouse_winrate)}%`),
  },
];

const RESULT_REST = [
  {
    key: "ihr",
    label: "IHR",
    width: 56,
    title: "inhouse rating for the lobby's season",
    valueOf: (p) => p.rating ?? -1,
    fmt: (p) => <InhouseRatingBadge rating={p.rating} />,
  },
  {
    key: "ihr_delta",
    label: "Δ",
    width: 44,
    title: "IHR change applied by this match",
    valueOf: (p) => p.rating_delta ?? 0,
    fmt: (p) => <RatingDelta delta={p.rating_delta} />,
  },
  {
    key: "kd",
    label: "K/D",
    width: 54,
    title: "kills / deaths",
    valueOf: (p) => p.kills ?? -1,
    fmt: (p) => (
      <>
        {p.kills ?? "—"}
        <span style={{ color: "var(--fg-3)" }}>/</span>
        {p.deaths ?? "—"}
      </>
    ),
  },
  {
    key: "adr",
    label: "ADR",
    width: 44,
    title: "average damage per round",
    valueOf: (p) => p.adr ?? -1,
    fmt: (p) => fmtNumber(p.adr, 0),
  },
  {
    key: "rating_hltv",
    label: "HLTV",
    width: 50,
    title: "HLTV 2.1 rating",
    valueOf: (p) => p.rating_hltv ?? -1,
    fmt: (p) => <RatingCell player={p} />,
  },
  {
    key: "top",
    label: "top",
    width: 28,
    title: "top highlight type",
    sortable: false,
    fmt: (p) => <TopHighlightCell type={p.top_highlight_type} />,
  },
];

function TopHighlightCell({ type }) {
  if (!type) return <span style={{ color: "var(--fg-3)" }}>—</span>;
  return (
    <span
      title={prettyHighlightType(type)}
      style={{
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        color: "var(--accent)",
      }}
    >
      <Icon name="bolt" size={11} />
    </span>
  );
}

// Player cell reuses the shared PlayerName component (avatar + display
// name + optional link), so every roster across the app renders this
// the same way. The InhouseMatchPlayer payload from the backend doesn't
// carry an `is_friend` flag, so PlayerName treats the row as linkable
// by default (which is what we want — the player profile page exists
// for every rostered SteamID).
function PlayerCell({ player }) {
  return <PlayerName player={player} size="sm" />;
}

function RatingCell({ player }) {
  const rating = player.rating_hltv;
  const color =
    rating == null
      ? "var(--fg-3)"
      : rating >= 1.2
        ? "var(--positive)"
        : rating < 0.85
          ? "var(--negative)"
          : "var(--fg-2)";
  const title = player.top_highlight_type
    ? `top highlight: ${prettyHighlightType(player.top_highlight_type)}`
    : "HLTV rating";
  return (
    <span style={{ color }} title={title}>
      {fmtNumber(rating, 2)}
    </span>
  );
}

function cell(bb) {
  return {
    padding: "6px 8px",
    fontSize: 13,
    color: "var(--fg-1)",
    borderBottom: bb,
    minWidth: 0,
  };
}

function cellMono(bb, color = "var(--fg-2)") {
  return {
    padding: "6px 8px",
    fontFamily: "var(--font-mono)",
    fontVariantNumeric: "tabular-nums",
    fontSize: 11,
    color,
    borderBottom: bb,
    textAlign: "right",
    whiteSpace: "nowrap",
  };
}

function HighlightFooter({ teasers, remaining, types }) {
  const hasLowlight = teasers.some((h) => h.polarity === "lowlight");
  const bgVar = hasLowlight ? "var(--danger, #d4574e)" : "var(--accent)";
  return (
    <div
      style={{
        padding: "10px 18px 14px",
        borderTop: "1px solid var(--border)",
        background: `color-mix(in oklab, ${bgVar} 4%, transparent)`,
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {teasers.map((h) => {
          const tone = polarityTone(h.polarity);
          const meta = highlightMeta(types, h.type);
          const who = h.player_display_name || h.player_alias || "";
          return (
            <div
              key={h.id ?? `${h.type}-${h.round_number}`}
              style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 13 }}
              title={meta.description || undefined}
            >
              <Icon name={tone.icon} size={13} style={{ color: tone.color }} />
              <span style={{ color: "var(--fg-1)" }}>{meta.label}</span>
              <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-2)" }}>
                {who}
                {h.round_number != null ? `${who ? " · " : ""}round ${h.round_number}` : ""}
              </span>
            </div>
          );
        })}
        {remaining > 0 && (
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              paddingLeft: 23,
            }}
          >
            +{remaining} more highlight{remaining > 1 ? "s" : ""}
          </div>
        )}
      </div>
    </div>
  );
}
