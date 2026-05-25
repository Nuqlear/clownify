// /admin/inhouse/lobbies/new — start a new inhouse 5v5.
//
// Active-season banner + ten-friend cap + map dropdown + Preview button
// + Launch button. Preview is a dry-run that calls the backend balancer
// and shows the proposed split. Launch performs the create flow:
// inserts the lobby row, scales cs2-server, RCONs matchzy_loadmatch_url.

import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  useCreateInhouseLobby,
  useInhouseMaps,
  useInhouseStatus,
  useLastLobbyRoster,
  usePlayers,
  usePreviewInhouseLobby,
} from "../../api/queries.js";
import { PlayerMultiSelect } from "../../components/PlayerMultiSelect.jsx";
import { Card, CardLabel } from "../../components/ui/Card.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { Chip } from "../../components/ui/Chip.jsx";
import { ErrorBox, Loading } from "../../components/Loading.jsx";
import { Avatar } from "../../components/ui/Avatar.jsx";
import { displayName } from "../../lib/format.js";

const MAX_PLAYERS = 10;

export function CreateLobby() {
  const navigate = useNavigate();
  const status = useInhouseStatus();
  const players = usePlayers();
  const maps = useInhouseMaps();
  const previewMut = usePreviewInhouseLobby();
  const createMut = useCreateInhouseLobby();
  const lastRoster = useLastLobbyRoster();

  const [selected, setSelected] = useState([]); // SteamID64 strings
  const [map, setMap] = useState("");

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

  const canPreview =
    activeSeason != null && selected.length === MAX_PLAYERS && map !== "";
  const canLaunch =
    canPreview && isRunnable && inFlight == null && !createMut.isPending;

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
            }}
          >
            <option value="">— pick a map —</option>
            {(maps.data?.items ?? []).map((m) => (
              <option key={m} value={m}>
                {m.replace(/^de_/, "")}
              </option>
            ))}
          </select>
        </div>

        <div style={{ display: "flex", gap: 8, marginTop: 16, justifyContent: "flex-end" }}>
          <Button
            variant="secondary"
            disabled={!canPreview || previewMut.isPending}
            onClick={() =>
              previewMut.mutate({
                player_steam_ids: selected,
                map,
              })
            }
          >
            {previewMut.isPending ? "previewing…" : "preview balance"}
          </Button>
          <Button
            variant="primary"
            disabled={!canLaunch}
            onClick={() =>
              createMut.mutate(
                { player_steam_ids: selected, map },
                {
                  onSuccess: (lobby) => navigate(`/inhouse/lobbies/${lobby.id}`),
                },
              )
            }
          >
            {createMut.isPending ? "launching…" : "launch"}
          </Button>
        </div>
        {previewMut.error && <ErrorBox error={previewMut.error} />}
        {createMut.error && <ErrorBox error={createMut.error} />}
      </Card>

      {previewMut.data && (
        <Card>
          <CardLabel>balance preview</CardLabel>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "1fr auto 1fr",
              alignItems: "stretch",
              gap: 0,
            }}
          >
            <TeamPreview
              label="Team A"
              ids={previewMut.data.team_a_player_ids}
              avg={previewMut.data.team_a_avg_rating}
              playersById={playersById}
            />
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: "var(--fg-3)",
                fontFamily: "var(--font-mono)",
                fontSize: 11,
                padding: "0 8px",
              }}
            >
              vs
            </div>
            <TeamPreview
              label="Team B"
              ids={previewMut.data.team_b_player_ids}
              avg={previewMut.data.team_b_avg_rating}
              playersById={playersById}
              align="right"
            />
          </div>
        </Card>
      )}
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
        ten friends · auto-balanced by season rating · cs2-server scales 0→1 on launch
      </div>
    </div>
  );
}

function TeamPreview({ label, ids, avg, playersById, align }) {
  return (
    <div
      style={{
        padding: "0 8px",
        textAlign: align === "right" ? "right" : "left",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "baseline",
          justifyContent: align === "right" ? "flex-end" : "flex-start",
          gap: 8,
          marginBottom: 6,
        }}
      >
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
          }}
        >
          {label}
        </span>
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-1)",
          }}
        >
          avg {Math.round(avg)}
        </span>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        {ids.map((sid) => {
          const p = playersById.get(sid) ?? { steam_id: sid };
          return (
            <div
              key={sid}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                justifyContent: align === "right" ? "flex-end" : "flex-start",
              }}
            >
              <Avatar player={p} size={20} />
              <span style={{ fontSize: 12, color: "var(--fg-1)" }}>
                {displayName(p)}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
