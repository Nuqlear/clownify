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
import { fmtNumber, fmtRelativeTime } from "../../lib/format.js";

const Highlights = lazy(() =>
  import("./Highlights.jsx").then((m) => ({ default: m.Highlights })),
);
const Timeline = lazy(() =>
  import("./Timeline.jsx").then((m) => ({ default: m.Timeline })),
);
const MapTab = lazy(() => import("./Map.jsx").then((m) => ({ default: m.MapTab })));
const Rounds = lazy(() =>
  import("./Rounds.jsx").then((m) => ({ default: m.Rounds })),
);
const Kills = lazy(() => import("./Kills.jsx").then((m) => ({ default: m.Kills })));
const Nades = lazy(() => import("./Nades.jsx").then((m) => ({ default: m.Nades })));

const TABS = [
  { to: "highlights", icon: "bolt",      label: "highlights" },
  { to: "timeline",   icon: "calendar",  label: "timeline" },
  { to: "map",        icon: "map",       label: "map" },
  { to: "rounds",     icon: "rounds",    label: "rounds" },
  { to: "kills",      icon: "crosshair", label: "kills" },
  { to: "nades",      icon: "bolt",      label: "nades" },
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
          <Route index element={<Highlights match={data} />} />
          <Route path="highlights" element={<Highlights match={data} />} />
          <Route path="timeline" element={<Timeline match={data} />} />
          <Route path="map" element={<MapTab match={data} />} />
          <Route path="rounds" element={<Rounds match={data} />} />
          <Route path="kills" element={<Kills match={data} />} />
          <Route path="nades" element={<Nades match={data} />} />
        </Routes>
      </Suspense>
    </div>
  );
}

function Header({ match, friendsInMatch }) {
  // Outcome from the perspective of the first friend in the match. Friends on
  // the same team see the same outcome; if they're split (rare), the
  // first-friend POV is good enough for the headline.
  const outcome = deriveOutcome(match, friendsInMatch[0]);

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
          <ScoreNum value={match.final_score_t} accent={outcome?.side === "T" && outcome?.tone === "win"} loss={outcome?.side === "T" && outcome?.tone === "loss"} />
          <span style={{ fontSize: 28, color: "var(--fg-3)" }}>—</span>
          <ScoreNum value={match.final_score_ct} accent={outcome?.side === "CT" && outcome?.tone === "win"} loss={outcome?.side === "CT" && outcome?.tone === "loss"} />
        </div>
      </div>

      {friendsInMatch.length > 0 && (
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
          </span>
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
  return (
    <div
      style={{
        width: 120,
        height: 90,
        borderRadius: "var(--radius-md)",
        background: "linear-gradient(135deg, #2a2a33, #17171d)",
        display: "flex",
        flexDirection: "column",
        justifyContent: "flex-end",
        padding: 12,
      }}
    >
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 9,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        map
      </span>
      <span
        style={{
          fontSize: 20,
          fontWeight: 600,
          color: "var(--fg-0)",
          marginTop: 2,
        }}
      >
        {map ?? "—"}
      </span>
    </div>
  );
}

function ScoreNum({ value, accent, loss }) {
  const color = accent ? "var(--positive)" : loss ? "var(--negative)" : "var(--fg-0)";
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
            label={label}
            // Treat /match/:id (no sub-path) as the Highlights tab.
            forceActive={t.to === "highlights" && onBase}
          />
        );
      })}
    </div>
  );
}

function TabLink({ to, icon, label, forceActive }) {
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
      <Icon name={icon} size={13} />
      <span>{label}</span>
    </NavLink>
  );
}

function deriveOutcome(match, friend) {
  if (!friend || match.final_score_t == null || match.final_score_ct == null) return null;
  const side = friend.side_start;
  if (side !== "T" && side !== "CT") return null;
  const mine = side === "T" ? match.final_score_t : match.final_score_ct;
  const opp = side === "T" ? match.final_score_ct : match.final_score_t;
  if (mine == null || opp == null) return null;
  if (mine > opp) return { tone: "win", label: "win", side };
  if (mine < opp) return { tone: "loss", label: "loss", side };
  return { tone: "draw", label: "draw", side };
}
