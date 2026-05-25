// Live veto / vote panel shown on the lobby page while the map is being
// chosen in the browser (selection.status === "in_progress").
//
// veto — teams alternate banning; only the current team's five can click,
//        last map standing is played. vote — all ten click a map to play.
// Admins can force-end the current step or override with a specific map.

import { useState } from "react";
import {
  useCastMapVote,
  useForceMap,
  useForceResolveSelection,
} from "../../api/queries.js";
import { Card } from "../ui/Card.jsx";
import { Button } from "../ui/Button.jsx";
import { Chip } from "../ui/Chip.jsx";
import { Avatar } from "../ui/Avatar.jsx";
import { MapIcon } from "../ui/MapIcon.jsx";
import { ErrorBox } from "../Loading.jsx";
import { mapMeta } from "../../lib/maps.js";

function teamLabel(team) {
  if (team === "team_a") return "Team 1";
  if (team === "team_b") return "Team 2";
  return "";
}

export function MapSelectionPanel({ selection, lobbyId, isAdmin, viewerSteamId, players }) {
  const voteMut = useCastMapVote(lobbyId);
  const resolveMut = useForceResolveSelection(lobbyId);
  const forceMapMut = useForceMap(lobbyId);
  const [forceChoice, setForceChoice] = useState("");

  const isVeto = selection.mode === "veto";
  const tallyByMap = new Map(selection.votes.map((t) => [t.map, t]));
  const myVote =
    selection.votes.find((t) => t.voter_steam_ids.includes(viewerSteamId))?.map ?? null;
  const canVote = selection.viewer_can_vote === true;

  return (
    <Card>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 10,
          flexWrap: "wrap",
          marginBottom: 14,
        }}
      >
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
            textTransform: "uppercase",
            letterSpacing: "0.08em",
          }}
        >
          {isVeto ? "map veto" : "map vote"}
        </span>
        <Chip tone={canVote ? "positive" : "neutral"}>
          {isVeto ? `${teamLabel(selection.current_team)} banning` : "voting open"}
        </Chip>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(132px, 1fr))",
          gap: 10,
        }}
      >
        {selection.remaining_maps.map((m) => (
          <MapTile
            key={m}
            map={m}
            tally={tallyByMap.get(m)}
            mine={myVote === m}
            isVeto={isVeto}
            canVote={canVote && !voteMut.isPending}
            onVote={() => voteMut.mutate(m)}
            players={players}
          />
        ))}
      </div>

      {selection.banned_maps.length > 0 && (
        <div style={{ marginTop: 14, display: "flex", flexDirection: "column", gap: 4 }}>
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 10,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
            }}
          >
            banned
          </span>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {selection.banned_maps.map((b, i) => (
              <span
                key={`${b.map}-${i}`}
                style={{
                  fontFamily: "var(--font-mono)",
                  fontSize: 12,
                  color: "var(--fg-3)",
                  textDecoration: "line-through",
                }}
                title={`${teamLabel(b.banned_by_team)} banned ${mapMeta(b.map).label}`}
              >
                {mapMeta(b.map).label}
                <span style={{ textDecoration: "none", color: "var(--fg-4, var(--fg-3))" }}>
                  {" "}· {teamLabel(b.banned_by_team)}
                </span>
              </span>
            ))}
          </div>
        </div>
      )}

      {voteMut.error && <ErrorBox error={voteMut.error} />}

      {isAdmin && (
        <div
          style={{
            marginTop: 16,
            paddingTop: 12,
            borderTop: "1px solid var(--border)",
            display: "flex",
            alignItems: "center",
            gap: 8,
            flexWrap: "wrap",
          }}
        >
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 10,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
            }}
          >
            admin
          </span>
          <Button
            variant="secondary"
            size="sm"
            disabled={resolveMut.isPending}
            onClick={() => resolveMut.mutate()}
            title="resolve this step with the votes cast so far"
          >
            {resolveMut.isPending ? "ending…" : isVeto ? "force-end ban" : "force-end vote"}
          </Button>
          <select
            value={forceChoice}
            onChange={(e) => setForceChoice(e.target.value)}
            style={{
              background: "var(--surface-1)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-sm)",
              color: "var(--fg-1)",
              fontSize: 12,
              padding: "5px 8px",
            }}
          >
            <option value="">force a map…</option>
            {selection.remaining_maps.map((m) => (
              <option key={m} value={m}>
                {mapMeta(m).label}
              </option>
            ))}
          </select>
          <Button
            variant="secondary"
            size="sm"
            disabled={!forceChoice || forceMapMut.isPending}
            onClick={() => forceMapMut.mutate(forceChoice)}
            title="cancel the selection and lock in this map"
          >
            {forceMapMut.isPending ? "forcing…" : "force"}
          </Button>
          {(resolveMut.error || forceMapMut.error) && (
            <ErrorBox error={resolveMut.error || forceMapMut.error} />
          )}
        </div>
      )}
    </Card>
  );
}

function MapTile({ map, tally, mine, isVeto, canVote, onVote, players }) {
  const meta = mapMeta(map);
  const voters = tally?.voter_steam_ids ?? [];
  const count = tally?.count ?? 0;
  return (
    <button
      type="button"
      disabled={!canVote}
      onClick={onVote}
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 6,
        padding: "12px 8px",
        background: mine ? "var(--surface-3)" : "var(--surface-1)",
        border: `1.5px solid ${mine ? "var(--accent)" : "var(--border)"}`,
        borderRadius: "var(--radius-md)",
        cursor: canVote ? "pointer" : "default",
        transition: "border-color var(--dur-fast) var(--ease-out)",
      }}
    >
      <MapIcon map={map} size={40} title={meta.label} />
      <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: meta.color }}>
        {meta.label}
      </span>
      <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
        {count} {isVeto ? (count === 1 ? "ban-vote" : "ban-votes") : count === 1 ? "vote" : "votes"}
      </span>
      {voters.length > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "center", gap: 2 }}>
          {voters.map((sid) => {
            const p = players.get(sid) ?? { steam_id: sid };
            return <Avatar key={sid} player={p} size={16} />;
          })}
        </div>
      )}
    </button>
  );
}
