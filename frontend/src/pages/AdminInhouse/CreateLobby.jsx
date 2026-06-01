// /admin/inhouse/lobbies/new — start a new inhouse 5v5.
//
// Active-season banner + ten-friend cap + map-selection mode + Launch
// button. Launch performs the create flow: inserts the lobby row, scales
// cs2-server, RCONs matchzy_loadmatch_url. Teams are auto-balanced by the
// backend at creation time.

import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  useCreateInhouseLobby,
  useInhouseMaps,
  useInhouseStatus,
  useLastLobbyRoster,
  usePlayers,
} from "../../api/queries.js";
import { PlayerMultiSelect } from "../../components/PlayerMultiSelect.jsx";
import { Card, CardLabel } from "../../components/ui/Card.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { Chip } from "../../components/ui/Chip.jsx";
import { ErrorBox, Loading } from "../../components/Loading.jsx";

const MAX_PLAYERS = 10;

export function CreateLobby() {
  const navigate = useNavigate();
  const status = useInhouseStatus();
  const players = usePlayers();
  const maps = useInhouseMaps();
  const createMut = useCreateInhouseLobby();
  const lastRoster = useLastLobbyRoster();

  const [selected, setSelected] = useState([]); // SteamID64 strings
  const [map, setMap] = useState("");
  const [mode, setMode] = useState("direct"); // direct | veto | vote
  const [algorithm, setAlgorithm] = useState("elo"); // elo | composite

  // /api/players already returns only friends (PlayerSummary has no
  // `is_friend` field). The `!== false` check is just defensive in case
  // the schema ever grows the flag and a non-friend leaks through.
  const friends = useMemo(
    () => (players.data ?? []).filter((p) => p.is_friend !== false),
    [players.data],
  );
  const playersById = useMemo(
    () => new Map(friends.map((p) => [p.steam_id, p])),
    [friends],
  );

  // Previous lobby's roster, intersected with the current friends list so a
  // since-un-friended player is dropped rather than injected as an id the
  // picker can't render. Capped defensively at MAX_PLAYERS.
  const lastRosterIds = useMemo(() => {
    const ids = lastRoster.data?.player_steam_ids ?? [];
    return ids.filter((id) => playersById.has(id)).slice(0, MAX_PLAYERS);
  }, [lastRoster.data, playersById]);

  const activeSeason = status.data?.active_season ?? null;
  const isRunnable = status.data?.is_inhouse_runnable === true;
  const inFlight = status.data?.in_flight_lobby_id ?? null;

  // veto / vote decide the map after launch, so they don't need one picked
  // here; direct still requires a map.
  const mapReady = mode !== "direct" || map !== "";
  const rosterReady =
    activeSeason != null && selected.length === MAX_PLAYERS && mapReady;
  const canLaunch =
    rosterReady && isRunnable && inFlight == null && !createMut.isPending;

  // Only `direct` carries a map in the create payload.
  const createPayload = () => ({
    player_steam_ids: selected,
    selection_mode: mode,
    balance_algorithm: algorithm,
    ...(mode === "direct" ? { map } : {}),
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <Header />

      {!activeSeason && (
        <Card>
          <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <Chip tone="loss">no active season</Chip>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)" }}>
              start one from the seasons page first.
            </span>
            <Link
              to="/admin/inhouse/seasons"
              style={{ marginLeft: "auto", fontSize: 12, color: "var(--accent)" }}
            >
              open seasons →
            </Link>
          </div>
        </Card>
      )}

      {activeSeason && !isRunnable && (
        <Card>
          <Chip tone="loss">inhouse not runnable</Chip>{" "}
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)" }}>
            missing RCON / matchzy / public-host env on the api Pod.
          </span>
        </Card>
      )}

      {activeSeason && inFlight != null && (
        <Card>
          <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <Chip tone="loss">lobby already in flight</Chip>
            <Link
              to={`/inhouse/lobbies/${inFlight}`}
              style={{ marginLeft: "auto", fontSize: 12, color: "var(--accent)" }}
            >
              open lobby {inFlight} →
            </Link>
          </div>
        </Card>
      )}

      <Card>
        <CardLabel>draft</CardLabel>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "auto 1fr",
            gap: 12,
            alignItems: "center",
          }}
        >
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
            players ({selected.length}/{MAX_PLAYERS})
          </span>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <PlayerMultiSelect
                players={friends}
                selected={selected}
                onChange={(next) => setSelected(next.slice(0, MAX_PLAYERS))}
                emptyLabel="pick ten friends"
                popoverHeader="friends (ten max)"
              />
            </div>
            <Button
              variant="secondary"
              disabled={lastRosterIds.length === 0}
              onClick={() => setSelected(lastRosterIds)}
              title="fill from the previous lobby's roster"
            >
              use last roster
            </Button>
          </div>

          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
            map
          </span>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <ModeTabs mode={mode} onChange={setMode} />
            {mode === "direct" ? (
              <select
                value={map}
                onChange={(e) => setMap(e.target.value)}
                style={{
                  background: "var(--surface-1)",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--radius-sm)",
                  color: "var(--fg-1)",
                  fontSize: 13,
                  padding: "8px 10px",
                  alignSelf: "flex-start",
                  minWidth: 160,
                }}
              >
                <option value="">— pick a map —</option>
                {(maps.data?.items ?? []).map((m) => (
                  <option key={m} value={m}>
                    {m.replace(/^de_/, "")}
                  </option>
                ))}
              </select>
            ) : (
              <span
                style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}
              >
                {mode === "veto"
                  ? "teams ban maps in the lobby after launch — last map standing"
                  : "everyone votes a map to play in the lobby after launch"}
              </span>
            )}
          </div>

          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
            balance
          </span>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <AlgorithmTabs algorithm={algorithm} onChange={setAlgorithm} />
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
              {algorithm === "elo"
                ? "split on season inhouse rating only"
                : "blend season rating with inhouse HLTV form (60/40)"}
            </span>
          </div>
        </div>

        <div style={{ display: "flex", gap: 8, marginTop: 16, justifyContent: "flex-end" }}>
          <Button
            variant="primary"
            disabled={!canLaunch}
            onClick={() =>
              createMut.mutate(createPayload(), {
                onSuccess: (lobby) => navigate(`/inhouse/lobbies/${lobby.id}`),
              })
            }
          >
            {createMut.isPending ? "launching…" : "launch"}
          </Button>
        </div>
        {createMut.error && <ErrorBox error={createMut.error} />}
      </Card>
    </div>
  );
}

const MODES = [
  { key: "direct", label: "pick map" },
  { key: "veto", label: "veto" },
  { key: "vote", label: "vote map" },
];

const ALGORITHMS = [
  { key: "elo", label: "rating" },
  { key: "composite", label: "rating + form" },
];

function AlgorithmTabs({ algorithm, onChange }) {
  return (
    <Tabs
      ariaLabel="balance algorithm"
      options={ALGORITHMS}
      active={algorithm}
      onChange={onChange}
    />
  );
}

function ModeTabs({ mode, onChange }) {
  return <Tabs ariaLabel="map selection mode" options={MODES} active={mode} onChange={onChange} />;
}

function Tabs({ ariaLabel, options, active, onChange }) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 4,
        padding: 2,
        background: "var(--surface-1)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-md)",
        alignSelf: "flex-start",
      }}
    >
      {options.map((m) => {
        const isActive = m.key === active;
        return (
          <button
            key={m.key}
            type="button"
            role="tab"
            aria-selected={isActive}
            onClick={() => onChange(m.key)}
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              padding: "5px 10px",
              border: "none",
              borderRadius: "var(--radius-sm)",
              background: isActive ? "var(--surface-3)" : "transparent",
              color: isActive ? "var(--fg-1)" : "var(--fg-3)",
              cursor: "pointer",
              transition: "background var(--dur-fast) var(--ease-out)",
            }}
          >
            {m.label}
          </button>
        );
      })}
    </div>
  );
}

function Header() {
  return (
    <div>
      <h1
        style={{
          fontSize: 32,
          fontWeight: 600,
          color: "var(--fg-0)",
          letterSpacing: "-0.02em",
          margin: 0,
        }}
      >
        new inhouse lobby
      </h1>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          color: "var(--fg-3)",
          marginTop: 4,
        }}
      >
        ten friends · auto-balanced teams · cs2-server scales 0→1 on launch
      </div>
    </div>
  );
}
