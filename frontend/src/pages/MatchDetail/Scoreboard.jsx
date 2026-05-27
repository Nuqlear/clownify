// Scoreboard tab — one wide sortable table per team. Players are grouped by
// `side_start` (the side they began the match on); teams swap sides at
// halftime, so the *team identity* is the start-side group, not the side
// label itself. The squad's team renders first.
//
// Column set covers the data we already compute, grouped left-to-right by
// signal density: core perf → duels → util. Every column is sortable + has
// a hover tooltip explaining the abbreviation.

import { useMemo } from "react";
import { Link } from "react-router-dom";
import { useCurrentUser } from "../../api/queries.js";
import { PlayerMultiSelect } from "../../components/PlayerMultiSelect.jsx";
import { PlayerName } from "../../components/PlayerName.jsx";
import { AwardBadge } from "../../components/match/AwardBadge.jsx";
import { Card } from "../../components/ui/Card.jsx";
import { Chip } from "../../components/ui/Chip.jsx";
import { Icon } from "../../components/ui/Icon.jsx";
import { CsRatingBadge, InhouseRatingBadge, RatingDelta } from "../../components/ui/CsRatingBadge.jsx";
import { fmtNumber } from "../../lib/format.js";
import { computeTeamScores } from "../../lib/teams.js";
import { codecs, useQueryState } from "../../lib/useQueryState.js";
import { SortHeader, useSort } from "./_sort.jsx";

// One source of truth for both the header (label + tooltip) and the cell
// renderer + the sort comparator. `valueOf` returns a sortable scalar;
// `fmt` returns the display string. `width` (px) drives the <colgroup> +
// table-layout:fixed so columns line up across the two per-team tables.
// The player column renders the nickname plus any clown / mvp award badge.
// Awards are derived server-side (match.awards) so the badge is just a
// steam_id match here. Built per-match so the closure captures the winners.
// Player column. With table-layout:fixed a width-less player column collapsed
// to a few px (the stat columns ate all the space) and the award badges fell
// off the row. We give it a fixed 170px and let the *name* clip (flex-shrink)
// while the badges stay flex-shrink:0, so crown / clown always render. The
// column widths are tuned so the whole table fits the content area without a
// horizontal scrollbar (the table is width:100% with no minWidth — see below).
function playerColumn(awards) {
  const clownId = awards?.clown_steam_id ?? null;
  const mvpId = awards?.mvp_steam_id ?? null;
  return {
    key: "player", label: "player", align: "left", width: 170,
    title: "click to sort by display name",
    valueOf: (p) => (p.display_name ?? p.alias ?? "").toLowerCase(),
    fmt: (p) => (
      <span style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
        <span style={{ minWidth: 0, overflow: "hidden", whiteSpace: "nowrap", flex: "0 1 auto" }}>
          <PlayerName player={p} side={p.side_start} />
        </span>
        {p.steam_id === mvpId && (
          <span style={{ flexShrink: 0 }}><AwardBadge kind="mvp" compact /></span>
        )}
        {p.steam_id === clownId && (
          <span style={{ flexShrink: 0 }}><AwardBadge kind="clown" compact /></span>
        )}
      </span>
    ),
  };
}

const PREMIER_RATING_COLUMNS = [
  { key: "csr", label: "PR", align: "left", width: 84,
    title: "Premier Rating leaving the match (before → after)",
    valueOf: (p) => p.premier_rank_after ?? p.premier_rank_before ?? -1,
    fmt: (p) => <CsRatingBadge rating={p.premier_rank_after ?? p.premier_rank_before} /> },

  { key: "csr_delta", label: "Δ", align: "left", width: 46,
    title: "PR change applied by this match",
    valueOf: (p) => (
      p.premier_rank_after != null && p.premier_rank_before != null
        ? p.premier_rank_after - p.premier_rank_before
        : -99999
    ),
    fmt: (p) => (
      <RatingDelta
        delta={
          p.premier_rank_after != null && p.premier_rank_before != null
            ? p.premier_rank_after - p.premier_rank_before
            : null
        }
      />
    ) },
];

const INHOUSE_RATING_COLUMNS = [
  { key: "ihr", label: "IHR", align: "left", width: 84,
    title: "Inhouse rating leaving the match (before → after)",
    valueOf: (p) => p.inhouse_rating_after ?? p.inhouse_rating_before ?? -1,
    fmt: (p) => <InhouseRatingBadge rating={p.inhouse_rating_after ?? p.inhouse_rating_before} /> },

  { key: "ihr_delta", label: "Δ", align: "left", width: 46,
    title: "IHR change applied by this match",
    valueOf: (p) => p.inhouse_rating_delta ?? -99999,
    fmt: (p) => <RatingDelta delta={p.inhouse_rating_delta} /> },
];

// Column widths are kept compact so the full table (player + 2 rating + 16
// stat columns) fits the content area without a horizontal scrollbar. The sum
// (~1040px) sits under the page's content width, and the table is width:100%
// so it grows to fill wider viewports; narrower ones share the space down.
const STAT_COLUMNS = [
  { key: "kills", label: "K", title: "kills", width: 40,
    valueOf: (p) => p.kills ?? 0, fmt: (p) => p.kills ?? 0 },
  { key: "assists", label: "A", title: "assists", width: 40,
    valueOf: (p) => p.assists ?? 0, fmt: (p) => p.assists ?? 0 },
  { key: "deaths", label: "D", title: "deaths", width: 40,
    valueOf: (p) => p.deaths ?? 0, fmt: (p) => p.deaths ?? 0 },
  { key: "dmg", label: "DMG", title: "total HP damage dealt across the match", width: 54,
    valueOf: (p) => p.damage_dealt ?? -1,
    fmt: (p) => p.damage_dealt ?? "—" },

  { key: "adr", label: "ADR", title: "avg HP damage per round (HP-clamped)", width: 56,
    valueOf: (p) => p.adr ?? -1, fmt: (p) => fmtNumber(p.adr, 1) },
  { key: "kast", label: "KAST", title: "% of rounds with a kill, assist, survival or trade", width: 52,
    valueOf: (p) => p.kast_percent ?? -1, fmt: (p) => pct(p.kast_percent) },
  { key: "hs", label: "HS%", title: "% of kills that were headshots", width: 48,
    valueOf: (p) => p.headshot_percent ?? -1, fmt: (p) => pct(p.headshot_percent) },
  { key: "rating", label: "HLTV", title: "HLTV 2.1 rating", width: 52,
    valueOf: (p) => p.rating_hltv ?? -1,
    fmt: (p) => fmtNumber(p.rating_hltv, 2),
    cellColor: (p) => ratingColor(p.rating_hltv) },

  { key: "mk", label: "MK", title: "highest multi-kill achieved (2K = double, 5K = ace)", width: 54,
    valueOf: (p) => maxMultiTier(p),
    fmt: multiKillSummary },
  { key: "ok", label: "OK", title: "opening kills (first kill of a round)", width: 40,
    valueOf: (p) => p.opening_kills ?? 0, fmt: (p) => p.opening_kills ?? 0 },
  { key: "od", label: "OD", title: "opening deaths (first death of a round)", width: 40,
    valueOf: (p) => p.opening_deaths ?? 0, fmt: (p) => p.opening_deaths ?? 0 },
  { key: "trade", label: "T%", title: "% of deaths that were traded by a teammate", width: 48,
    valueOf: (p) => p.trade_percent ?? -1, fmt: (p) => pct(p.trade_percent) },
  { key: "clutch", label: "CL", title: "clutches won / attempted (across 1v1..1v5)", width: 48,
    valueOf: (p) => clutchSortValue(p), fmt: clutchSummary },

  { key: "util", label: "UTL", title: "total utility damage (HE + molotov)", width: 48,
    valueOf: (p) => p.util_damage_total ?? 0, fmt: (p) => p.util_damage_total ?? 0 },
  // NOTE: the FA (flash-assist) column was dropped so the player column has
  // room for the clown / mvp badges without the table getting wider. Flash
  // assists still surface on the records page ("Most flash assists").
  { key: "ef", label: "EF", title: "enemies flashed across all flashbangs", width: 40,
    valueOf: (p) => p.enemies_flashed ?? 0, fmt: (p) => p.enemies_flashed ?? 0 },
  { key: "flashes", label: "FL", title: "flashbangs thrown", width: 40,
    valueOf: (p) => p.flashes_thrown ?? 0, fmt: (p) => p.flashes_thrown ?? 0 },
];

function columnsForSource(source, awards) {
  const rating = source === "inhouse" ? INHOUSE_RATING_COLUMNS : PREMIER_RATING_COLUMNS;
  return [playerColumn(awards), ...rating, ...STAT_COLUMNS];
}

function pct(n) {
  if (n == null) return "—";
  return `${Math.round(n)}%`;
}
function ratingColor(r) {
  if (r == null) return "var(--fg-1)";
  if (r >= 1.20) return "var(--positive)";
  if (r < 0.90) return "var(--negative)";
  return "var(--fg-0)";
}
function maxMultiTier(p) {
  if ((p.multi_5k ?? 0) > 0) return 5_000 + p.multi_5k;
  if ((p.multi_4k ?? 0) > 0) return 4_000 + p.multi_4k;
  if ((p.multi_3k ?? 0) > 0) return 3_000 + p.multi_3k;
  if ((p.multi_2k ?? 0) > 0) return 2_000 + p.multi_2k;
  return 0;
}
function multiKillSummary(p) {
  if ((p.multi_5k ?? 0) > 0) return `5K×${p.multi_5k}`;
  if ((p.multi_4k ?? 0) > 0) return `4K×${p.multi_4k}`;
  if ((p.multi_3k ?? 0) > 0) return `3K×${p.multi_3k}`;
  if ((p.multi_2k ?? 0) > 0) return `2K×${p.multi_2k}`;
  return "—";
}
function clutchWon(p) {
  return (p.clutch_1v1_won ?? 0) + (p.clutch_1v2_won ?? 0)
       + (p.clutch_1v3_won ?? 0) + (p.clutch_1v4_won ?? 0)
       + (p.clutch_1v5_won ?? 0);
}
function clutchAtt(p) {
  return (p.clutch_1v1_att ?? 0) + (p.clutch_1v2_att ?? 0)
       + (p.clutch_1v3_att ?? 0) + (p.clutch_1v4_att ?? 0)
       + (p.clutch_1v5_att ?? 0);
}
function clutchSortValue(p) {
  // Rank by wins desc, then attempts desc.
  return clutchWon(p) * 100 + clutchAtt(p);
}
function clutchSummary(p) {
  const att = clutchAtt(p);
  if (att === 0) return "—";
  return `${clutchWon(p)}/${att}`;
}

export function Scoreboard({ match }) {
  const [filterPlayers, setFilterPlayers] = useQueryState("sb_players", [], codecs.csv);
  const me = useCurrentUser();
  const mySteamId = me.data?.steam_id ?? null;

  const allPlayers = match.players ?? [];

  // Pickable players: friends first, then by display name. Same shape used
  // by the existing PlayerMultiSelect.
  const pickableOptions = useMemo(() => {
    return [...allPlayers].sort((a, b) => {
      if (a.is_friend !== b.is_friend) return a.is_friend ? -1 : 1;
      return (a.display_name ?? a.alias ?? "").localeCompare(b.display_name ?? b.alias ?? "");
    });
  }, [allPlayers]);

  const matchesFilter = (p) =>
    filterPlayers.length === 0 || filterPlayers.includes(p.steam_id);

  const tPlayers   = allPlayers.filter((p) => p.side_start === "T"  && matchesFilter(p));
  const ctPlayers  = allPlayers.filter((p) => p.side_start === "CT" && matchesFilter(p));
  const unassigned = allPlayers.filter(
    (p) => p.side_start !== "T" && p.side_start !== "CT" && matchesFilter(p),
  );

  const friendOnT  = tPlayers.some((p) => p.is_friend);
  const friendOnCT = ctPlayers.some((p) => p.is_friend);
  // Friends on both teams → tiebreak by which side the signed-in viewer is
  // on. Anonymous viewer (or viewer not in this match) → no "your squad"
  // chip at all in that case.
  const friendsOnBothTeams = friendOnT && friendOnCT;
  const meOnT  = !!mySteamId && tPlayers.some((p)  => p.steam_id === mySteamId);
  const meOnCT = !!mySteamId && ctPlayers.some((p) => p.steam_id === mySteamId);
  const isYoursT  = friendsOnBothTeams ? meOnT  : friendOnT;
  const isYoursCT = friendsOnBothTeams ? meOnCT : friendOnCT;

  if (!allPlayers.length) {
    return (
      <Card>
        <div style={{ padding: 24, color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 12 }}>
          no player stats on this match yet
        </div>
      </Card>
    );
  }

  const teams = computeTeamScores(match.rounds, allPlayers);
  const columns = useMemo(
    () => columnsForSource(match.source, match.awards),
    [match.source, match.awards],
  );

  // Nudge: an inhouse match whose crown and/or clown hasn't been decided yet
  // (either award still null) gets a call-to-action above the tables pointing
  // viewers at the crown & clown tab to cast their vote.
  const isInhouse = match.source === "inhouse";
  const votingUndecided =
    isInhouse && (!match.awards?.mvp_steam_id || !match.awards?.clown_steam_id);

  const teamBlocks = [];
  if (tPlayers.length > 0) {
    teamBlocks.push({
      key: "T", label: "team 1", startedAs: "T",
      accent: "var(--orange-400)",
      score: teams.teamT.score, players: tPlayers, isYours: isYoursT,
      sortParamKey: "t_sort",
    });
  }
  if (ctPlayers.length > 0) {
    teamBlocks.push({
      key: "CT", label: "team 2", startedAs: "CT",
      accent: "var(--info)",
      score: teams.teamCt.score, players: ctPlayers, isYours: isYoursCT,
      sortParamKey: "ct_sort",
    });
  }
  // Squad team first.
  teamBlocks.sort((a, b) => Number(b.isYours) - Number(a.isYours));

  const visibleCount = tPlayers.length + ctPlayers.length + unassigned.length;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <PlayerMultiSelect
          players={pickableOptions}
          selected={filterPlayers}
          onChange={setFilterPlayers}
          emptyLabel="all players"
          popoverHeader="players"
        />
        {filterPlayers.length > 0 && (
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
            }}
          >
            showing {visibleCount} of {allPlayers.length}
          </span>
        )}
      </div>

      {votingUndecided && <VoteNudge matchId={match.match_id} />}

      {teamBlocks.map((t) => (
        <TeamCard
          key={t.key}
          label={t.label}
          startedAs={t.startedAs}
          accent={t.accent}
          score={t.score}
          players={t.players}
          isYours={t.isYours}
          sortParamKey={t.sortParamKey}
          columns={columns}
        />
      ))}
      {unassigned.length > 0 && (
        <TeamCard
          label="unassigned" startedAs=""
          accent="var(--fg-3)" score={null} players={unassigned}
          note="no side_start recorded — backfill by re-parsing this match"
          columns={columns}
        />
      )}
      {visibleCount === 0 && (
        <Card>
          <div style={{ color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 12 }}>
            no players match this filter
          </div>
        </Card>
      )}
    </div>
  );
}

// Call-to-action linking to the crown & clown tab while voting is still open.
function VoteNudge({ matchId }) {
  return (
    <Link
      to={`/match/${matchId}/votes`}
      style={{
        display: "flex",
        alignItems: "center",
        gap: 10,
        padding: "10px 14px",
        borderRadius: "var(--radius-md)",
        border: "1px solid var(--border)",
        background: "color-mix(in oklab, var(--accent) 7%, transparent)",
        color: "var(--fg-1)",
        textDecoration: "none",
        fontSize: 13,
      }}
    >
      <span style={{ fontSize: 16, lineHeight: 1 }} aria-hidden>
        👑🤡
      </span>
      <span style={{ flex: 1, minWidth: 0 }}>
        crown &amp; clown isn't decided yet — open the{" "}
        <span style={{ color: "var(--accent)", fontWeight: 600 }}>crown &amp; clown</span> tab and
        cast your vote
      </span>
      <Icon name="chevronR" size={14} style={{ color: "var(--fg-3)" }} />
    </Link>
  );
}

function TeamCard({ label, startedAs, accent, score, players, note, isYours, sortParamKey, columns }) {
  const sort = useSort({ key: "rating", direction: "desc", paramKey: sortParamKey });
  const sortedPlayers = useMemo(() => sort.apply(players, columns), [players, sort.key, sort.direction, columns]);

  return (
    <Card padded={false}>
      <div
        style={{
          display: "flex",
          alignItems: "baseline",
          justifyContent: "space-between",
          padding: "12px 18px",
          borderBottom: "1px solid var(--border)",
          gap: 12,
        }}
      >
        <div style={{ display: "flex", alignItems: "baseline", gap: 10, minWidth: 0, flexWrap: "wrap" }}>
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 12,
              fontWeight: 600,
              color: accent,
              textTransform: "uppercase",
              letterSpacing: "0.1em",
            }}
          >
            {label}
          </span>
          {startedAs && (
            <span
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 10,
                color: "var(--fg-3)",
                textTransform: "uppercase",
                letterSpacing: "0.08em",
              }}
              title="side this team started on; teams swap at halftime"
            >
              started {startedAs}
            </span>
          )}
          {isYours && <Chip tone="accent">your squad</Chip>}
        </div>
        {score != null && (
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontVariantNumeric: "tabular-nums",
              fontSize: 26,
              fontWeight: 600,
              color: "var(--fg-0)",
            }}
          >
            {score}
          </span>
        )}
      </div>
      {/* No minWidth: the column widths sum to ~1040px (< the content area),
          and width:100% lets the table grow to fill the viewport, so it fits
          without a horizontal scrollbar. The overflowX wrapper stays only as a
          graceful fallback for very narrow (mobile) widths. */}
      <div style={{ overflowX: "auto" }}>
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
                  align={c.align ?? "right"}
                  style={SB_HEADER_STYLE}
                />
              ))}
            </tr>
          </thead>
          <tbody>
            {sortedPlayers.map((p, i) => {
              const last = i === sortedPlayers.length - 1;
              const bb = last ? "none" : "1px solid var(--border)";
              return (
                <tr key={p.steam_id}>
                  {columns.map((c) => (
                    <td
                      key={c.key}
                      style={
                        c.align === "left"
                          ? cell(bb)
                          : cellMono(bb, c.cellColor ? c.cellColor(p) : "var(--fg-1)")
                      }
                    >
                      {c.fmt(p)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {note && (
        <div
          style={{
            padding: "8px 18px",
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: "var(--fg-3)",
            borderTop: "1px solid var(--border)",
          }}
        >
          {note}
        </div>
      )}
    </Card>
  );
}

// Compact header padding (overrides SortHeader's default 8px 12px) so the
// narrow stat columns + the active-sort ▲/▼ arrow don't clip the label.
const SB_HEADER_STYLE = { padding: "8px 8px" };

function cell(bb) {
  return {
    padding: "8px 10px",
    fontSize: 13,
    color: "var(--fg-1)",
    borderBottom: bb,
  };
}

function cellMono(bb, color = "var(--fg-1)") {
  return {
    padding: "8px 8px",
    fontFamily: "var(--font-mono)",
    fontVariantNumeric: "tabular-nums",
    fontSize: 12,
    color,
    borderBottom: bb,
    textAlign: "right",
    whiteSpace: "nowrap",
  };
}
