// Match detail. Single fetch at the top level; tabs read from the same
// payload. The hero header lays out map tile + score + squad avatars per
// the design-system kit (MatchDetail.jsx mockup), and the tab strip is the
// underline-on-active variant from the same source.

import { lazy, Suspense, useState } from "react";
import {
  Link,
  NavLink,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from "react-router-dom";

import { useCurrentUser, useDeleteMatch, useMatch } from "../../api/queries.js";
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
const RoundReplays = lazy(() =>
  import("./RoundReplays.jsx").then((m) => ({ default: m.RoundReplays })),
);
// Old timeline-style rounds view — kept reachable at /timeline only.
const Rounds = lazy(() =>
  import("./Rounds.jsx").then((m) => ({ default: m.Rounds })),
);
const Kills = lazy(() => import("./Kills.jsx").then((m) => ({ default: m.Kills })));
const Nades = lazy(() => import("./Nades.jsx").then((m) => ({ default: m.Nades })));
const Head = lazy(() => import("./Head.jsx").then((m) => ({ default: m.Head })));
const Votes = lazy(() => import("./Votes.jsx").then((m) => ({ default: m.Votes })));

const TABS = [
  { to: "scoreboard", icon: "list",      label: "scoreboard" },
  { to: "highlights", icon: "bolt",      label: "highlights" },
  { to: "rounds",     icon: "rounds",    label: "rounds" },
  { to: "head",       icon: "users",     label: "head-to-head" },
  { to: "kills",      icon: "crosshair", label: "kills" },
  { to: "nades",      weapon: "hegrenade", label: "nades" },
  { to: "map",        icon: "map",       label: "map" },
  // Clown / MVP voting only applies to inhouse matches — filtered out of
  // the strip for Premier (the /votes route stays wired so deep links
  // resolve, but Votes itself renders an inhouse-only notice).
  { to: "votes",      icon: "trophy",    label: "crown & clown", inhouseOnly: true },
  // /timeline route is still wired (Routes block) so deep links to the old
  // timeline view resolve, but it's not in the tab strip.
];

export function MatchDetail() {
  const { matchId } = useParams();
  const navigate = useNavigate();
  const { data, isLoading, isError, error } = useMatch(matchId);
  const me = useCurrentUser();
  const deleteMut = useDeleteMatch();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const location = useLocation();

  if (isLoading) return <Loading label="loading match…" />;
  if (isError) return <ErrorBox error={error} />;

  const base = `/match/${matchId}`;
  const onBase = location.pathname === base || location.pathname === `${base}/`;
  const friendsInMatch = data.players.filter((p) => p.is_friend);
  const isAdmin = me.data?.is_admin === true;
  const isInhouse = data.source === "inhouse";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
        }}
      >
        <Button
          variant="ghost"
          size="sm"
          as={Link}
          to="/"
          style={{ padding: "4px 8px", color: "var(--fg-3)" }}
        >
          <Icon name="arrowL" size={12} /> back to feed
        </Button>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {data.download_status === "complete" && (
            <Button
              variant="secondary"
              size="sm"
              as="a"
              href={`/api/match/${matchId}/demo`}
              download
              title="download .dem.bz2"
            >
              <Icon name="arrowDown" size={13} /> download demo
            </Button>
          )}
          {isAdmin && (
            <AdminDeleteControl
              confirmDelete={confirmDelete}
              setConfirmDelete={setConfirmDelete}
              onDelete={() =>
                deleteMut.mutate(matchId, {
                  onSuccess: () => navigate("/"),
                })
              }
              deletePending={deleteMut.isPending}
              isInhouse={data.source === "inhouse"}
            />
          )}
        </div>
      </div>
      {deleteMut.error && <ErrorBox error={deleteMut.error} />}

      <MatchHeader match={data} friendsInMatch={friendsInMatch} />

      <TabStrip
        base={base}
        onBase={onBase}
        highlightCount={data.highlights.length}
        isInhouse={isInhouse}
      />

      <Suspense fallback={<Loading label="loading tab…" />}>
        <Routes>
          <Route index element={<Scoreboard match={data} />} />
          <Route path="scoreboard" element={<Scoreboard match={data} />} />
          <Route path="highlights" element={<Highlights match={data} />} />
          <Route path="map" element={<MapTab match={data} />} />
          <Route path="rounds" element={<RoundReplays match={data} />} />
          <Route path="timeline" element={<Rounds match={data} />} />
          <Route path="kills" element={<Kills match={data} />} />
          <Route path="nades" element={<Nades match={data} />} />
          <Route path="head" element={<Head match={data} />} />
          <Route path="votes" element={<Votes match={data} />} />
        </Routes>
      </Suspense>
    </div>
  );
}

// Admin-only "delete match" affordance with confirm step. For inhouse
// matches the backend reverts player ratings and deletes the linked lobby
// before deletion, but only when this is the latest rating event for every
// affected player — otherwise it returns 409 and the ErrorBox above relays
// the message.
function AdminDeleteControl({
  confirmDelete,
  setConfirmDelete,
  onDelete,
  deletePending,
  isInhouse,
}) {
  if (!confirmDelete) {
    return (
      <Button variant="danger" size="sm" onClick={() => setConfirmDelete(true)}>
        delete match
      </Button>
    );
  }
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
        }}
      >
        {isInhouse
          ? "the lobby is deleted and ratings reverted (only if this is the latest inhouse match)"
          : "this is permanent"}
      </span>
      <Button
        variant="ghost"
        size="sm"
        onClick={() => setConfirmDelete(false)}
        disabled={deletePending}
      >
        back
      </Button>
      <Button variant="danger" size="sm" onClick={onDelete} disabled={deletePending}>
        {deletePending ? "deleting…" : "confirm delete"}
      </Button>
    </div>
  );
}

function TabStrip({ base, onBase, highlightCount, isInhouse }) {
  const tabs = TABS.filter((t) => !t.inhouseOnly || isInhouse);
  return (
    <div
      style={{
        display: "flex",
        gap: 4,
        borderBottom: "1px solid var(--border)",
        flexWrap: "wrap",
      }}
    >
      {tabs.map((t) => {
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

