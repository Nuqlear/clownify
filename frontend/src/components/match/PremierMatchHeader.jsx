// Premier match detail header — extracted from `pages/MatchDetail/index.jsx`
// with no behavior change. Friend-perspective layout: map tile + score
// (with friend-team color) + friend avatars on the right.

import { Link } from "react-router-dom";
import { Avatar } from "../ui/Avatar.jsx";
import { Chip } from "../ui/Chip.jsx";
import { MapIcon } from "../ui/MapIcon.jsx";
import { fmtRelativeTime } from "../../lib/format.js";
import { mapMeta } from "../../lib/maps.js";
import { computeTeamScores } from "../../lib/teams.js";

export function PremierMatchHeader({ match, friendsInMatch }) {
  // Team-identity scores: walk the rounds list accounting for halftime + OT
  // side swaps, so we display "13-7" the way the in-game scoreboard does —
  // not "11-9" as you'd get from summing T-side and CT-side rounds.
  const teams = computeTeamScores(match.rounds, match.players);
  const outcome = deriveOutcomeFromTeams(teams, friendsInMatch[0]);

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
          {outcome && <Chip tone={outcome.tone}>{outcome.label.toUpperCase()}</Chip>}
          {match.analysis_status !== "complete" && (
            <Chip tone="neutral">analysis: {match.analysis_status}</Chip>
          )}
          <span style={{ whiteSpace: "nowrap" }}>
            {match.match_type || "premier"} · {fmtRelativeTime(match.played_at)}
            {match.duration_seconds
              ? ` · ${Math.round(match.duration_seconds / 60)} min`
              : ""}
            {match.rounds?.length ? ` · ${match.rounds.length} rounds` : ""}
          </span>
        </div>

        <div style={{ display: "flex", alignItems: "baseline", gap: 14, flexWrap: "wrap" }}>
          <ScoreNum value={teams.teamT.score} color={teams.teamT.color} />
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
          <ScoreNum value={teams.teamCt.score} color={teams.teamCt.color} />
        </div>
      </div>

      {friendsInMatch.length > 0 && (
        <FriendsBlock match={match} friendsInMatch={friendsInMatch} />
      )}
    </div>
  );
}

function FriendsBlock({ match, friendsInMatch }) {
  const startSides = new Set(friendsInMatch.map((p) => p.side_start).filter(Boolean));
  const start = startSides.size === 1 ? [...startSides][0] : null;
  const color =
    start === "T"
      ? "var(--orange-400)"
      : start === "CT"
        ? "var(--info)"
        : "var(--fg-3)";

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 8 }}>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
          whiteSpace: "nowrap",
        }}
      >
        your squad
        {start && (
          <>
            {" · started "}
            <span style={{ color }}>{start}</span>
          </>
        )}
      </span>
      <div style={{ display: "flex", gap: 4 }}>
        {friendsInMatch.map((p) => (
          <Link
            key={p.steam_id}
            to={`/players/${p.steam_id}`}
            title={
              p.alias && p.display_name && p.alias !== p.display_name
                ? `${p.display_name} — aka ${p.alias}`
                : p.display_name || p.alias
            }
            style={{ borderBottom: "none" }}
          >
            <Avatar player={p} size={28} />
          </Link>
        ))}
      </div>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
          whiteSpace: "nowrap",
        }}
      >
        {friendsInMatch.length} of {match.players.length} friends
      </span>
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

function deriveOutcomeFromTeams(teams, friend) {
  if (!friend) return null;
  const side = friend.side_start;
  if (side !== "T" && side !== "CT") return null;
  const mine = side === "T" ? teams.teamT.score : teams.teamCt.score;
  const opp = side === "T" ? teams.teamCt.score : teams.teamT.score;
  if (mine > opp) return { tone: "win", label: "win", side };
  if (mine < opp) return { tone: "loss", label: "loss", side };
  return { tone: "draw", label: "draw", side };
}
