// Match detail. Single fetch at the top level; tabs read from the same
// payload. The hero header lays out map tile + score + squad avatars per
// the design-system kit (MatchDetail.jsx mockup), and the tab strip is the
// underline-on-active variant from the same source.

import { lazy, Suspense } from "react";
import {
  Link,
  NavLink,
  Outlet,
  Route,
  Routes,
  useLocation,
  useParams,
} from "react-router-dom";

import { useMatch } from "../../api/queries.js";
import { ErrorBox, Loading } from "../../components/Loading.jsx";
import { Avatar } from "../../components/ui/Avatar.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { Chip } from "../../components/ui/Chip.jsx";
import { Icon } from "../../components/ui/Icon.jsx";
import { MapIcon } from "../../components/ui/MapIcon.jsx";
import { WeaponIcon } from "../../components/ui/WeaponIcon.jsx";
import { fmtNumber, fmtRelativeTime } from "../../lib/format.js";
import { mapMeta } from "../../lib/maps.js";
import { computeTeamScores } from "../../lib/teams.js";

const Scoreboard = lazy(() =>
  import("./Scoreboard.jsx").then((m) => ({ default: m.Scoreboard })),
);
const Highlights = lazy(() =>
  import("./Highlights.jsx").then((m) => ({ default: m.Highlights })),
);
const MapTab = lazy(() => import("./Map.jsx").then((m) => ({ default: m.MapTab })));
const Rounds = lazy(() =>
  import("./Rounds.jsx").then((m) => ({ default: m.Rounds })),
);
const Kills = lazy(() => import("./Kills.jsx").then((m) => ({ default: m.Kills })));
const Nades = lazy(() => import("./Nades.jsx").then((m) => ({ default: m.Nades })));
const Head = lazy(() => import("./Head.jsx").then((m) => ({ default: m.Head })));

const TABS = [
  { to: "scoreboard", icon: "list",      label: "scoreboard" },
  { to: "highlights", icon: "bolt",      label: "highlights" },
  { to: "map",        icon: "map",       label: "map" },
  { to: "head",       icon: "users",     label: "head-to-head" },
  { to: "kills",      icon: "crosshair", label: "kills" },
  { to: "nades",      weapon: "hegrenade", label: "nades" },
  // /rounds route is still wired (Routes block) so deep links resolve, but
  // it's no longer in the tab strip.
];

export function MatchDetail() {
  const { matchId } = useParams();
  const { data, isLoading, isError, error } = useMatch(matchId);
  const location = useLocation();

  if (isLoading) return <Loading label="loading match…" />;
  if (isError) return <ErrorBox error={error} />;

  const base = `/match/${matchId}`;
  const onBase = location.pathname === base || location.pathname === `${base}/`;
  const friendsInMatch = data.players.filter((p) => p.is_friend);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      <Button
        variant="ghost"
        size="sm"
        as={Link}
        to="/"
        style={{ alignSelf: "flex-start", padding: "4px 8px", color: "var(--fg-3)" }}
      >
        <Icon name="arrowL" size={12} /> back to feed
      </Button>

      <Header match={data} friendsInMatch={friendsInMatch} />

      <TabStrip base={base} onBase={onBase} highlightCount={data.highlights.length} />

      <Suspense fallback={<Loading label="loading tab…" />}>
        <Routes>
          <Route index element={<Scoreboard match={data} />} />
          <Route path="scoreboard" element={<Scoreboard match={data} />} />
          <Route path="highlights" element={<Highlights match={data} />} />
          <Route path="map" element={<MapTab match={data} />} />
          <Route path="rounds" element={<Rounds match={data} />} />
          <Route path="timeline" element={<Rounds match={data} />} />
          <Route path="kills" element={<Kills match={data} />} />
          <Route path="nades" element={<Nades match={data} />} />
          <Route path="head" element={<Head match={data} />} />
        </Routes>
      </Suspense>
    </div>
  );
}

function Header({ match, friendsInMatch }) {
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
          {outcome && (
            <Chip tone={outcome.tone}>{outcome.label.toUpperCase()}</Chip>
          )}
          {match.analysis_status !== "complete" && (
            <Chip tone="neutral">analysis: {match.analysis_status}</Chip>
          )}
          <span style={{ whiteSpace: "nowrap" }}>
            premier · {fmtRelativeTime(match.played_at)}
            {match.duration_seconds
              ? ` · ${Math.round(match.duration_seconds / 60)} min`
              : ""}
            {match.rounds?.length
              ? ` · ${match.rounds.length} rounds`
              : ""}
          </span>
        </div>

        <div style={{ display: "flex", alignItems: "baseline", gap: 14, flexWrap: "wrap" }}>
          <ScoreNum value={teams.teamT.score} color={teams.teamT.color} />
          <span style={{ fontSize: 48, color: "var(--fg-muted)", fontFamily: "var(--font-mono)", lineHeight: 1 }}>-</span>
          <ScoreNum value={teams.teamCt.score} color={teams.teamCt.color} />
        </div>
      </div>

      {friendsInMatch.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 8 }}>
          {(() => {
            // Show which side the squad started on. Friends on opposite sides
            // (rare, but possible in mixed lobbies) collapse to "—" since
            // there's no single answer.
            const startSides = new Set(friendsInMatch.map((p) => p.side_start).filter(Boolean));
            const start = startSides.size === 1 ? [...startSides][0] : null;
            const color = start === "T" ? "var(--orange-400)" : start === "CT" ? "var(--info)" : "var(--fg-3)";
            return (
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
            );
          })()}
          <div style={{ display: "flex", gap: 4 }}>
            {friendsInMatch.map((p) => (
              <Link
                key={p.steam_id}
                to={`/players/${p.steam_id}`}
                title={p.alias && p.display_name && p.alias !== p.display_name
                  ? `${p.display_name} — aka ${p.alias}`
                  : p.display_name || p.alias}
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
      )}
    </div>
  );
}

function MapTile({ map }) {
  const meta = mapMeta(map);
  return (
    <MapIcon
      map={map}
      size={88}
      title={meta.label}
      style={{ display: "block" }}
    />
  );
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

function TabStrip({ base, onBase, highlightCount }) {
  return (
    <div
      style={{
        display: "flex",
        gap: 4,
        borderBottom: "1px solid var(--border)",
        flexWrap: "wrap",
      }}
    >
      {TABS.map((t) => {
        const label =
          t.to === "highlights" && highlightCount > 0
            ? `${t.label} · ${highlightCount}`
            : t.label;
        return (
          <TabLink
            key={t.to}
            to={`${base}/${t.to}`}
            icon={t.icon}
            weapon={t.weapon}
            label={label}
            // /match/:id with no sub-path renders <Scoreboard /> (see Routes
            // below), so the active underline should land on Scoreboard too.
            forceActive={t.to === "scoreboard" && onBase}
          />
        );
      })}
    </div>
  );
}

function TabLink({ to, icon, weapon, label, forceActive }) {
  return (
    <NavLink
      to={to}
      style={({ isActive }) => {
        const active = isActive || forceActive;
        return {
          display: "inline-flex",
          alignItems: "center",
          gap: 6,
          padding: "10px 14px",
          background: "transparent",
          border: "none",
          borderBottom: "2px solid " + (active ? "var(--accent)" : "transparent"),
          marginBottom: -1,
          color: active ? "var(--fg-0)" : "var(--fg-3)",
          fontFamily: "var(--font-sans)",
          fontSize: 13,
          fontWeight: active ? 500 : 400,
          textDecoration: "none",
          transition: "all var(--dur-fast) var(--ease-out)",
        };
      }}
    >
      {weapon ? <WeaponIcon weapon={weapon} size={14} /> : <Icon name={icon} size={13} />}
      <span>{label}</span>
    </NavLink>
  );
}

function deriveOutcomeFromTeams(teams, friend) {
  if (!friend) return null;
  const side = friend.side_start;
  if (side !== "T" && side !== "CT") return null;
  const mine = side === "T" ? teams.teamT.score : teams.teamCt.score;
  const opp  = side === "T" ? teams.teamCt.score : teams.teamT.score;
  if (mine > opp) return { tone: "win", label: "win", side };
  if (mine < opp) return { tone: "loss", label: "loss", side };
  return { tone: "draw", label: "draw", side };
}
