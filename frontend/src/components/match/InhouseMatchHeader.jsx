// Inhouse match detail header — team-vs-team layout, both rosters at
// equal weight (no friend-perspective reordering). Replaces Premier's
// rank / share-code affordance with a season-name + "Inhouse" badge,
// and adds a link to the originating lobby for viewers authorized to
// see it.
//
// The viewer-authorization check is "admin || steam_id in either
// roster" — but the lobby page itself gates server_password at the API
// layer, so the link can be shown to everyone (the page will just hide
// the connect-string for non-authorized viewers).

import { Link } from "react-router-dom";
import { Avatar } from "../ui/Avatar.jsx";
import { Chip } from "../ui/Chip.jsx";
import { MapIcon } from "../ui/MapIcon.jsx";
import { displayName, fmtRelativeTime } from "../../lib/format.js";
import { mapMeta } from "../../lib/maps.js";

export function InhouseMatchHeader({ match }) {
  const teamA = match.players.filter(
    (p) => p.team_assignment === "A" || p.side_start === "T",
  );
  const teamB = match.players.filter((p) => !teamA.includes(p));
  // Note: inhouse rosters are stored on `inhouse_lobbies.team_a/b_player_ids`
  // and propagated through `match_players.side_start`. The fallback above
  // partitions by side_start so we still produce two columns even if the
  // detail payload doesn't carry an explicit team assignment.

  const teamAScore = scoreFor(teamA);
  const teamBScore = scoreFor(teamB);

  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "auto 1fr auto",
        gap: 28,
        alignItems: "center",
      }}
    >
      <MapTile map={match.map} />

      <div style={{ minWidth: 0 }}>
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
            marginBottom: 8,
            display: "flex",
            alignItems: "center",
            gap: 10,
            flexWrap: "wrap",
          }}
        >
          <Chip tone="positive">INHOUSE</Chip>
          {match.season_id != null && (
            <span style={{ color: "var(--fg-2)" }}>season {match.season_id}</span>
          )}
          {match.analysis_status !== "complete" && (
            <Chip tone="neutral">analysis: {match.analysis_status}</Chip>
          )}
          <span style={{ whiteSpace: "nowrap" }}>
            {fmtRelativeTime(match.played_at)}
            {match.duration_seconds
              ? ` · ${Math.round(match.duration_seconds / 60)} min`
              : ""}
            {match.rounds?.length ? ` · ${match.rounds.length} rounds` : ""}
          </span>
          {match.inhouse_lobby_id && (
            <Link
              to={`/inhouse/lobbies/${match.inhouse_lobby_id}`}
              style={{ color: "var(--accent)", marginLeft: "auto" }}
            >
              lobby #{match.inhouse_lobby_id} →
            </Link>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "baseline", gap: 14, flexWrap: "wrap" }}>
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
            }}
          >
            Team A
          </span>
          <ScoreNum value={teamAScore} color="var(--fg-1)" />
          <span
            style={{
              fontSize: 48,
              color: "var(--fg-muted)",
              fontFamily: "var(--font-mono)",
              lineHeight: 1,
            }}
          >
            -
          </span>
          <ScoreNum value={teamBScore} color="var(--fg-1)" />
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
            }}
          >
            Team B
          </span>
        </div>
      </div>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "auto auto",
          gap: 16,
          alignItems: "flex-start",
        }}
      >
        <RosterStack label="Team A" players={teamA} />
        <RosterStack label="Team B" players={teamB} />
      </div>
    </div>
  );
}

function RosterStack({ label, players }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-end" }}>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {label}
      </span>
      <div style={{ display: "flex", gap: 4 }}>
        {players.map((p) => (
          <Link
            key={p.steam_id}
            to={`/players/${p.steam_id}`}
            title={displayName(p)}
            style={{ borderBottom: "none" }}
          >
            <Avatar player={p} size={24} />
          </Link>
        ))}
      </div>
    </div>
  );
}

function MapTile({ map }) {
  const meta = mapMeta(map);
  return <MapIcon map={map} size={88} title={meta.label} style={{ display: "block" }} />;
}

function ScoreNum({ value, color }) {
  return (
    <span
      style={{
        fontFamily: "var(--font-mono)",
        fontVariantNumeric: "tabular-nums",
        fontSize: 60,
        fontWeight: 500,
        lineHeight: 1,
        letterSpacing: "-0.03em",
        color,
      }}
    >
      {value ?? "—"}
    </span>
  );
}

function scoreFor(team) {
  // team_score is mirrored across every roster member for that team;
  // pick the first non-null value.
  for (const p of team) {
    if (p.team_score != null) return p.team_score;
  }
  return null;
}
