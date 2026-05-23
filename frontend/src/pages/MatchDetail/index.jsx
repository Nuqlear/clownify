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
import { Button } from "../../components/ui/Button.jsx";
import { Icon } from "../../components/ui/Icon.jsx";
import { WeaponIcon } from "../../components/ui/WeaponIcon.jsx";
import { MatchHeader } from "../../components/match/MatchHeader.jsx";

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
  { to: "head",       icon: "users",     label: "head-to-head" },
  { to: "kills",      icon: "crosshair", label: "kills" },
  { to: "nades",      weapon: "hegrenade", label: "nades" },
  { to: "map",        icon: "map",       label: "map" },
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

      <MatchHeader match={data} friendsInMatch={friendsInMatch} />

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

