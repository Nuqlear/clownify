// Rounds tab — one row per round, expand any row to watch the full round as
// a streaming 2D replay. Same interaction model as the Highlights tab: a
// sortable table whose rows expand inline to the shared <MatchReplay>.
//
// The replay window is the round's stored [start_tick, end_tick]; MatchReplay
// pads it and streams the frames, so even a 2-minute round plays smoothly.

import { Fragment, lazy, Suspense, useEffect, useMemo, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { Card } from "../../components/ui/Card.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { Icon } from "../../components/ui/Icon.jsx";
import { Empty, Loading } from "../../components/Loading.jsx";
import { RoundFilter } from "../../components/RoundFilter.jsx";
import { fmtDuration } from "../../lib/format.js";
import { sideSwitchRounds } from "../../lib/teams.js";
import { codecs, useQueryState } from "../../lib/useQueryState.js";
import { HalftimeRow } from "./Kills.jsx";
import { SortHeader, useSort } from "./_sort.jsx";

const MatchReplay = lazy(() =>
  import("../../components/MatchReplay.jsx").then((m) => ({ default: m.MatchReplay })),
);

const WIN_TYPE = {
  bomb: { icon: "bolt", tint: "var(--accent)", label: "bomb" },
  defuse: { icon: "swords", tint: "var(--info)", label: "defuse" },
  elim: { icon: "crosshair", tint: "var(--negative)", label: "elimination" },
  time: { icon: "calendar", tint: "var(--fg-3)", label: "time" },
};

const SIDE_TINT = { T: "var(--orange-400)", CT: "var(--info)" };

const COLUMNS = [
  { key: "rank", label: "#", sortable: false },
  { key: "round_number", label: "round", valueOf: (r) => r.round_number ?? 0 },
  { key: "winner_side", label: "winner", valueOf: (r) => r.winner_side ?? "" },
  { key: "win_type", label: "win type", valueOf: (r) => r.win_type ?? "" },
  { key: "duration_seconds", label: "duration", valueOf: (r) => r.duration_seconds ?? 0 },
  { key: "actions", label: "", sortable: false },
];

export function RoundReplays({ match }) {
  const [filterRounds, setFilterRounds] = useQueryState("r_rounds", [], codecs.csvNumbers);
  const [search, setSearch] = useSearchParams();
  const expanded = search.get("round");
  const setExpanded = (idOrNull) => {
    const sp = new URLSearchParams(search);
    if (idOrNull == null) sp.delete("round");
    else sp.set("round", String(idOrNull));
    setSearch(sp, { replace: true });
  };
  const replayRef = useRef(null);
  useEffect(() => {
    if (expanded && replayRef.current) {
      replayRef.current.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }, [expanded]);

  const sort = useSort({ key: "round_number", direction: "asc", paramKey: "r_sort" });

  const rows = useMemo(() => {
    let r = match.rounds ?? [];
    if (filterRounds.length > 0) r = r.filter((x) => filterRounds.includes(x.round_number));
    return sort.apply(r, COLUMNS);
  }, [match.rounds, filterRounds, sort.key, sort.direction]);

  // Halftime/OT divider rows show only when sorted by round ascending so they
  // mark a meaningful before/after split (same convention as Kills/Nades).
  const swapRounds = useMemo(() => new Set(sideSwitchRounds(match.rounds ?? [])), [match.rounds]);
  const showDividers = sort.key === "round_number" && sort.direction === "asc";

  if (!match.rounds || match.rounds.length === 0) {
    return <Empty>no rounds recorded for this match yet.</Empty>;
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
          <RoundFilter rounds={match.rounds} selected={filterRounds} onChange={setFilterRounds} />
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
            }}
          >
            {rows.length} of {match.rounds.length}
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
                  align={c.key === "duration_seconds" || c.key === "actions" ? "right" : "left"}
                />
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const last = i === rows.length - 1;
              const isOpen = expanded != null && String(r.round_number) === expanded;
              const bottom = last && !isOpen ? "none" : "1px solid var(--border)";
              const wt = WIN_TYPE[r.win_type ?? ""] ?? null;
              const canReplay = r.start_tick != null && r.end_tick != null;
              const prev = i > 0 ? rows[i - 1] : null;
              const crossedSwap =
                showDividers && prev && r.round_number !== prev.round_number && swapRounds.has(r.round_number);
              return (
                <Fragment key={r.round_number}>
                  {crossedSwap && <HalftimeRow round={r.round_number} cols={COLUMNS.length} />}
                  <tr>
                    <td style={cell(bottom, "var(--fg-3)")}>{i + 1}</td>
                    <td style={{ ...cell(bottom), color: "var(--fg-0)", fontWeight: 600 }}>
                      R{r.round_number}
                    </td>
                    <td style={cell(bottom)}>
                      <span style={{ color: SIDE_TINT[r.winner_side] ?? "var(--fg-3)" }}>
                        {r.winner_side ?? "—"}
                      </span>
                    </td>
                    <td style={cell(bottom, "var(--fg-2)")}>
                      {wt ? (
                        <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: wt.tint }}>
                          <Icon name={wt.icon} size={12} />
                          {wt.label}
                        </span>
                      ) : (
                        <span style={{ color: "var(--fg-muted)" }}>—</span>
                      )}
                    </td>
                    <td style={{ ...cell(bottom, "var(--fg-2)"), textAlign: "right" }}>
                      {r.duration_seconds ? fmtDuration(r.duration_seconds) : "—"}
                    </td>
                    <td style={{ ...cell(bottom), textAlign: "right" }}>
                      <Button
                        variant={isOpen ? "primary" : "ghost"}
                        size="sm"
                        disabled={!canReplay}
                        onClick={() => setExpanded(isOpen ? null : r.round_number)}
                        title={canReplay ? "watch 2D replay" : "no tick data stored for this round"}
                      >
                        <Icon name="map" size={11} />
                        {isOpen ? "close" : "replay"}
                      </Button>
                    </td>
                  </tr>
                  {isOpen && canReplay && (
                    <tr ref={replayRef}>
                      <td
                        colSpan={COLUMNS.length}
                        style={{
                          padding: 16,
                          background: "var(--surface-2)",
                          borderBottom: last ? "none" : "1px solid var(--border)",
                        }}
                      >
                        <Suspense fallback={<Loading label="loading replay…" />}>
                          <MatchReplay
                            matchId={match.match_id}
                            mapSlug={match.map}
                            startTick={r.start_tick}
                            endTick={r.end_tick}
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
