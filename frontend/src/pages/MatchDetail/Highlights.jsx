// Highlights tab — every detected highlight. Filter by player + round
// (shared multi-select popovers), sort by header click, and expand any row
// to see the inline 2D replay over the highlight's tick window.
//
// Steam deep links are disabled post-S3 migration, so the secondary CS2
// button only appears when the backend opts back in to deep linking.

import { Fragment, lazy, Suspense, useEffect, useMemo, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { Card } from "../../components/ui/Card.jsx";
import { Avatar } from "../../components/ui/Avatar.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { Icon } from "../../components/ui/Icon.jsx";
import { highlightMeta, polarityTone, prettyHighlightType } from "../../components/MatchCard.jsx";
import { useHighlightTypeLookup } from "../../api/queries.js";
import { Empty, Loading } from "../../components/Loading.jsx";
import { PlayerMultiSelect } from "../../components/PlayerMultiSelect.jsx";
import { RoundFilter } from "../../components/RoundFilter.jsx";
import { PolarityFilter } from "../../components/PolarityFilter.jsx";
import { displayName } from "../../lib/format.js";
import { codecs, useQueryState } from "../../lib/useQueryState.js";
import { SortHeader, useSort } from "./_sort.jsx";

const MatchReplay = lazy(() =>
  import("../../components/MatchReplay.jsx").then((m) => ({ default: m.MatchReplay })),
);

const COLUMNS = [
  { key: "rank",         label: "#",            sortable: false },
  { key: "type",         label: "type",         valueOf: (h) => String(h.type) },
  { key: "player",       label: "player",       valueOf: (h, ctx) => displayName(ctx.players[h.player_steam_id] ?? { steam_id: h.player_steam_id }).toLowerCase() },
  { key: "round_number", label: "round",        valueOf: (h) => h.round_number ?? 0 },
  { key: "significance", label: "significance", valueOf: (h) => h.significance_score ?? 0 },
  { key: "actions",      label: "",             sortable: false },
];

export function Highlights({ match }) {
  const [filterPlayers, setFilterPlayers] = useQueryState("hl_players", [], codecs.csv);
  const [filterRounds, setFilterRounds] = useQueryState("hl_rounds", [], codecs.csvNumbers);
  const [filterPolarity, setFilterPolarity] = useQueryState("hl_pol", "all");
  const [search, setSearch] = useSearchParams();
  const expandedId = search.get("highlight");
  const setExpanded = (idOrNull) => {
    const sp = new URLSearchParams(search);
    if (idOrNull == null) sp.delete("highlight");
    else sp.set("highlight", String(idOrNull));
    setSearch(sp, { replace: true });
  };
  const replayRef = useRef(null);
  useEffect(() => {
    if (expandedId && replayRef.current) {
      replayRef.current.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }, [expandedId]);
  const types = useHighlightTypeLookup();

  const sort = useSort({ key: "significance", direction: "desc", paramKey: "hl_sort" });

  const players = useMemo(
    () => Object.fromEntries(match.players.map((p) => [p.steam_id, p])),
    [match.players],
  );

  // Players visible in the filter popover: every player who has at least one
  // highlight in this match. Friends first, then by display name.
  const playersInHighlights = useMemo(() => {
    const ids = new Set();
    for (const h of match.highlights ?? []) ids.add(h.player_steam_id);
    return (match.players ?? [])
      .filter((p) => ids.has(p.steam_id))
      .sort((a, b) => {
        if (a.is_friend !== b.is_friend) return a.is_friend ? -1 : 1;
        return displayName(a).localeCompare(displayName(b));
      });
  }, [match.players, match.highlights]);

  const rows = useMemo(() => {
    let r = match.highlights ?? [];
    if (filterPlayers.length > 0) r = r.filter((h) => filterPlayers.includes(h.player_steam_id));
    if (filterRounds.length > 0)  r = r.filter((h) => filterRounds.includes(h.round_number));
    if (filterPolarity !== "all") r = r.filter((h) => (h.polarity ?? "positive") === filterPolarity);
    return sort.apply(r, COLUMNS, { players });
  }, [match.highlights, filterPlayers, filterRounds, filterPolarity, sort.key, sort.direction, players]);

  if (!match.highlights || match.highlights.length === 0) {
    return <Empty>no highlights detected for this match yet.</Empty>;
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <Card padded={false}>
        <div
          style={{
            padding: "12px 18px",
            borderBottom: "1px solid var(--border)",
            display: "flex",
            flexWrap: "wrap",
            gap: 10,
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <PlayerMultiSelect
              players={playersInHighlights}
              selected={filterPlayers}
              onChange={setFilterPlayers}
              emptyLabel="all players"
              popoverHeader="players"
            />
            <RoundFilter
              rounds={match.rounds}
              selected={filterRounds}
              onChange={setFilterRounds}
            />
            <PolarityFilter value={filterPolarity} onChange={setFilterPolarity} />
          </div>
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
            }}
          >
            {rows.length} of {match.highlights.length}
          </span>
        </div>

        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <SortHeader
                  key={c.key}
                  column={c}
                  sort={sort}
                  align={c.key === "round_number" || c.key === "significance" || c.key === "actions" ? "right" : "left"}
                />
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((h, i) => {
              const p = players[h.player_steam_id];
              const last = i === rows.length - 1;
              const isOpen = expandedId != null && String(h.id) === expandedId;
              const bottom = (last && !isOpen) ? "none" : "1px solid var(--border)";
              return (
                <Fragment key={h.id}>
                  <tr>
                    <td style={cell(bottom, "var(--fg-3)")}>{i + 1}</td>
                    <td style={{ ...cell(bottom), padding: "10px 14px" }}>
                      {(() => {
                        const tone = polarityTone(h.polarity);
                        const meta = highlightMeta(types, h.type);
                        return (
                          <div
                            style={{ display: "flex", alignItems: "center", gap: 8 }}
                            title={meta.description || undefined}
                          >
                            <Icon name={tone.icon} size={12} style={{ color: tone.color }} />
                            <span style={{ fontSize: 13, color: "var(--fg-1)", fontFamily: "var(--font-sans)" }}>
                              {meta.label}
                            </span>
                          </div>
                        );
                      })()}
                    </td>
                    <td style={{ ...cell(bottom), padding: "10px 14px" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        {p && <Avatar player={p} size={22} />}
                        <span style={{ fontSize: 13, color: "var(--fg-1)", fontFamily: "var(--font-sans)" }}>
                          {p ? displayName(p) : "unknown"}
                        </span>
                      </div>
                    </td>
                    <td style={{ ...cell(bottom, "var(--fg-2)"), textAlign: "right" }}>
                      round {h.round_number}
                    </td>
                    <td style={{ ...cell(bottom), textAlign: "right" }}>
                      <SignificanceBar score={h.significance_score ?? 0} />
                    </td>
                    <td style={{ ...cell(bottom), textAlign: "right" }}>
                      <div style={{ display: "inline-flex", gap: 6, justifyContent: "flex-end" }}>
                        <Button
                          variant={isOpen ? "primary" : "ghost"}
                          size="sm"
                          onClick={() => setExpanded(isOpen ? null : h.id)}
                          title="watch 2D replay"
                        >
                          <Icon name="map" size={11} />
                          {isOpen ? "close" : "replay"}
                        </Button>
                        {h.steam_deep_link && (
                          <Button
                            variant="ghost"
                            size="sm"
                            as="a"
                            href={h.steam_deep_link}
                            title="open in CS2"
                          >
                            <Icon name="ext" size={11} />
                            CS2
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                  {isOpen && (
                    <tr ref={replayRef}>
                      <td colSpan={6} style={{ padding: 16, background: "var(--surface-2)", borderBottom: last ? "none" : "1px solid var(--border)" }}>
                        <Suspense fallback={<Loading label="loading replay…" />}>
                          <MatchReplay
                            matchId={match.match_id}
                            mapSlug={match.map}
                            startTick={h.tick_start}
                            endTick={h.tick_end}
                            highlightedSteamId={h.player_steam_id}
                            players={match.players}
                          />
                        </Suspense>
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

function cell(bottomBorder, color = "var(--fg-1)") {
  return {
    padding: "10px 14px",
    borderBottom: bottomBorder,
    fontFamily: "var(--font-mono)",
    fontVariantNumeric: "tabular-nums",
    fontSize: 13,
    color,
  };
}

function SignificanceBar({ score }) {
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
      <div
        style={{
          width: 80,
          height: 4,
          background: "var(--surface-3)",
          borderRadius: 999,
          overflow: "hidden",
        }}
      >
        <div style={{ height: "100%", width: `${Math.min(100, score)}%`, background: "var(--accent)" }} />
      </div>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          fontVariantNumeric: "tabular-nums",
          color: "var(--fg-2)",
          minWidth: 26,
          textAlign: "right",
        }}
      >
        {score}
      </span>
    </div>
  );
}
