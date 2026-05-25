// `/inhouse/lobbies/:id` — shared lobby page.
//
// Top-level route (NOT under /admin/) because non-admin selected players
// need to see the connect string. Cancel is admin-only.
//
// Connect-info gating happens at the API layer (the connect string is
// null in the response unless viewer is admin OR selected). There is no
// join password — matchzy gates access by SteamID roster. We just
// render what the API gave us.

import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  useCancelInhouseLobby,
  useCurrentUser,
  useDeleteInhouseLobby,
  useInhouseLobby,
} from "../../api/queries.js";
import { Card } from "../../components/ui/Card.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { MapSelectionPanel } from "../../components/inhouse/MapSelectionPanel.jsx";
import { resolveHostToIp } from "../../lib/doh.js";
import { Chip } from "../../components/ui/Chip.jsx";
import { CsRatingBadge, InhouseRatingBadge } from "../../components/ui/CsRatingBadge.jsx";
import { PlayerName } from "../../components/PlayerName.jsx";
import { ErrorBox, Loading } from "../../components/Loading.jsx";
import { fmtRelativeTime } from "../../lib/format.js";
import { SortHeader, useSort } from "../MatchDetail/_sort.jsx";

const STATUS_TONE = {
  pending: "neutral",
  live: "positive",
  complete: "neutral",
  cancelled: "loss",
};

const POD_TONE = {
  absent: "neutral",
  scaling: "neutral",
  pending: "neutral",
  running: "positive",
  terminating: "loss",
};

const LAUNCH_TONE = {
  queued: "neutral",
  in_progress: "neutral",
  done: "positive",
  failed: "loss",
};

const LAUNCH_LABEL = {
  queued: "queued — worker will pick up shortly",
  in_progress: "starting server (scale-up → SteamCMD → matchzy boot)",
  done: "server ready",
  failed: "launch failed",
};

export function LobbyDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const lobby = useInhouseLobby(id);
  const me = useCurrentUser();
  const cancelMut = useCancelInhouseLobby();
  const deleteMut = useDeleteInhouseLobby();
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  if (lobby.isLoading) return <Loading label="loading lobby…" />;
  if (lobby.isError) return <ErrorBox error={lobby.error} />;
  if (!lobby.data) return null;

  const data = lobby.data;
  const isAdmin = me.data?.is_admin === true;
  const selectionInProgress = data.selection?.status === "in_progress";
  const playersById = new Map(
    [...(data.team_a ?? []), ...(data.team_b ?? [])].map((p) => [p.steam_id, p]),
  );
  const cancelled = data.status === "cancelled";
  // Hide launch-progress chatter once the lobby is cancelled — the
  // launch state freezes at whatever it was at cancellation time and
  // displaying "queued" or "in_progress" then is misleading.
  const showLaunchProgress =
    !cancelled &&
    (data.launch_status === "queued" ||
      data.launch_status === "in_progress" ||
      data.launch_status === "failed");

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <HeroHeader
        lobby={data}
        isAdmin={isAdmin}
        cancelled={cancelled}
        showLaunchProgress={showLaunchProgress}
        confirmCancel={confirmCancel}
        setConfirmCancel={setConfirmCancel}
        onCancel={() =>
          cancelMut.mutate(id, {
            onSuccess: () => setConfirmCancel(false),
          })
        }
        cancelPending={cancelMut.isPending}
        confirmDelete={confirmDelete}
        setConfirmDelete={setConfirmDelete}
        onDelete={() =>
          deleteMut.mutate(id, {
            onSuccess: () => navigate("/"),
          })
        }
        deletePending={deleteMut.isPending}
      />
      {cancelMut.error && <ErrorBox error={cancelMut.error} />}
      {deleteMut.error && <ErrorBox error={deleteMut.error} />}

      {selectionInProgress && (
        <MapSelectionPanel
          selection={data.selection}
          lobbyId={id}
          isAdmin={isAdmin}
          viewerSteamId={me.data?.steam_id}
          players={playersById}
        />
      )}

      <TeamCard label="Team 1" players={data.team_a} sortParamKey="ta_sort" />
      <TeamCard label="Team 2" players={data.team_b} sortParamKey="tb_sort" />

      {data.match_id && (
        <div>
          <Link
            to={`/match/${data.match_id}`}
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 12,
              color: "var(--accent)",
            }}
          >
            open parsed match →
          </Link>
        </div>
      )}
    </div>
  );
}

function HeroHeader({
  lobby,
  isAdmin,
  cancelled,
  showLaunchProgress,
  confirmCancel,
  setConfirmCancel,
  onCancel,
  cancelPending,
  confirmDelete,
  setConfirmDelete,
  onDelete,
  deletePending,
}) {
  const canCancel = isAdmin && lobby.status !== "complete" && !cancelled;
  // Delete is the terminal-state counterpart of cancel: once the lobby
  // is cancelled or complete, an admin can wipe the row. Pending/live
  // lobbies must hit cancel first (the backend returns 409 otherwise).
  const canDelete =
    isAdmin && (lobby.status === "cancelled" || lobby.status === "complete");
  const launching =
    !cancelled &&
    (lobby.launch_status === "queued" || lobby.launch_status === "in_progress");
  return (
    <Card>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: 16,
          flexWrap: "wrap",
        }}
      >
        <div style={{ minWidth: 0, flex: 1 }}>
          <h1
            style={{
              fontSize: 28,
              fontWeight: 600,
              color: "var(--fg-0)",
              letterSpacing: "-0.02em",
              margin: 0,
            }}
          >
            inhouse lobby #{lobby.id}
          </h1>
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 12,
              color: "var(--fg-3)",
              marginTop: 6,
              display: "flex",
              alignItems: "center",
              gap: 10,
              flexWrap: "wrap",
            }}
          >
            <span>season {lobby.season_id}</span>
            <span>·</span>
            <span>
              {lobby.map
                ? lobby.map.replace(/^de_/, "")
                : lobby.selection?.mode === "veto"
                  ? "veto in progress"
                  : "vote in progress"}
            </span>
            <span>·</span>
            <span>created {fmtRelativeTime(lobby.created_at)}</span>
            {lobby.started_at && (
              <>
                <span>·</span>
                <span>started {fmtRelativeTime(lobby.started_at)}</span>
              </>
            )}
            {lobby.ended_at && (
              <>
                <span>·</span>
                <span>
                  {cancelled ? "cancelled " : "ended "}
                  {fmtRelativeTime(lobby.ended_at)}
                </span>
              </>
            )}
          </div>
        </div>
        {canCancel && (
          !confirmCancel ? (
            <Button variant="danger" onClick={() => setConfirmCancel(true)}>
              cancel lobby
            </Button>
          ) : (
            <div style={{ display: "flex", gap: 8 }}>
              <Button variant="ghost" onClick={() => setConfirmCancel(false)} disabled={cancelPending}>
                back
              </Button>
              <Button variant="danger" onClick={onCancel} disabled={cancelPending}>
                {cancelPending ? "cancelling…" : "confirm cancel"}
              </Button>
            </div>
          )
        )}
        {canDelete && (
          !confirmDelete ? (
            <Button variant="danger" onClick={() => setConfirmDelete(true)}>
              delete lobby
            </Button>
          ) : (
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span
                style={{
                  fontFamily: "var(--font-mono)",
                  fontSize: 11,
                  color: "var(--fg-3)",
                }}
              >
                {lobby.match_id
                  ? "the parsed match is deleted and its ratings reverted (only if this is the latest inhouse match)"
                  : "this is permanent"}
              </span>
              <Button variant="ghost" onClick={() => setConfirmDelete(false)} disabled={deletePending}>
                back
              </Button>
              <Button variant="danger" onClick={onDelete} disabled={deletePending}>
                {deletePending ? "deleting…" : "confirm delete"}
              </Button>
            </div>
          )
        )}
      </div>

      <div
        style={{
          marginTop: 14,
          display: "flex",
          alignItems: "center",
          gap: 8,
          flexWrap: "wrap",
        }}
      >
        <Chip tone={STATUS_TONE[lobby.status] || "neutral"}>
          {lobby.status === "complete" && !lobby.match_id
            ? "awaiting parse"
            : lobby.status}
        </Chip>
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: "var(--fg-3)",
          }}
        >
          pod
        </span>
        <Chip tone={POD_TONE[lobby.server_status] || "neutral"}>{lobby.server_status}</Chip>
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: "var(--fg-3)",
          }}
        >
          launch
        </span>
        <Chip tone={LAUNCH_TONE[lobby.launch_status] || "neutral"}>
          {lobby.launch_status}
        </Chip>
      </div>

      {showLaunchProgress && (
        <div
          style={{
            marginTop: 10,
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: lobby.launch_status === "failed" ? "var(--loss)" : "var(--fg-3)",
          }}
        >
          {LAUNCH_LABEL[lobby.launch_status]}
          {lobby.launch_attempts > 1 && (
            <span style={{ color: "var(--fg-3)" }}>
              {" "}· attempt {lobby.launch_attempts}
            </span>
          )}
          {lobby.launch_error && (
            <div style={{ marginTop: 6, color: "var(--loss)" }}>{lobby.launch_error}</div>
          )}
        </div>
      )}

      {lobby.connect_options?.length > 0 && !cancelled ? (
        <ConnectStrip options={lobby.connect_options} />
      ) : launching ? (
        <ConnectPlaceholder />
      ) : null}
    </Card>
  );
}

function ConnectPlaceholder() {
  return (
    <div
      style={{
        marginTop: 14,
        display: "flex",
        alignItems: "center",
        gap: 10,
        padding: "12px 14px",
        background: "var(--surface-1)",
        border: "1px dashed var(--border)",
        borderRadius: "var(--radius-md)",
      }}
    >
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
          flexShrink: 0,
        }}
      >
        connect to server
      </span>
      <span
        style={{
          flex: 1,
          minWidth: 0,
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          color: "var(--fg-3)",
          fontStyle: "italic",
        }}
      >
        server starting — connect string appears here once ready
      </span>
    </div>
  );
}

// Region preference is sticky across lobbies — a player in RU always wants
// the RU endpoint — so we persist the choice in localStorage.
const CONNECT_REGION_KEY = "clownify.connectRegion";

// Split `steam://connect/HOST:PORT` back into its parts so we can rebuild the
// deep link against a DoH-resolved IP. Returns null if it doesn't match.
function parseConnectUrl(connectUrl) {
  const addr = connectUrl?.replace(/^steam:\/\/connect\//, "");
  const idx = addr?.lastIndexOf(":");
  if (!addr || idx <= 0) return null;
  return { host: addr.slice(0, idx), port: addr.slice(idx + 1) };
}

function ConnectStrip({ options }) {
  const [copied, setCopied] = useState(false);
  const [region, setRegion] = useState(() => {
    try {
      return localStorage.getItem(CONNECT_REGION_KEY) || options[0].key;
    } catch {
      return options[0].key;
    }
  });
  // Fall back to the first option (geo/auto) when the saved region isn't
  // offered for this lobby (e.g. saved "ru" but only geo is configured).
  const selected = options.find((o) => o.key === region) ?? options[0];
  const chooseRegion = (key) => {
    setRegion(key);
    try {
      localStorage.setItem(CONNECT_REGION_KEY, key);
    } catch {
      /* storage may be denied — selection still works for this view */
    }
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(selected.connect);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard may be denied — user can still select manually */
    }
  };

  // Steam's `steam://connect/` deep link needs an IP, not a hostname, so we
  // DoH-resolve the selected host client-side and rebuild the link. Results
  // are cached per host (keyed by selected.key, which is the host); a stored
  // null means "tried, failed" so we don't refetch — we just fall back to the
  // original domain `connect_url`. The console `connect` string is left as the
  // domain (the engine resolves DNS for it).
  const [resolved, setResolved] = useState({});
  const parsed = useMemo(() => parseConnectUrl(selected.connect_url), [selected.connect_url]);
  useEffect(() => {
    if (!parsed || selected.key in resolved) return;
    let cancelled = false;
    resolveHostToIp(parsed.host).then((ip) => {
      if (!cancelled) setResolved((prev) => ({ ...prev, [selected.key]: ip }));
    });
    return () => {
      cancelled = true;
    };
  }, [selected.key, parsed, resolved]);
  const ip = resolved[selected.key];
  const joinUrl = ip && parsed ? `steam://connect/${ip}:${parsed.port}` : selected.connect_url;

  return (
    <div
      style={{
        marginTop: 14,
        display: "flex",
        flexDirection: "column",
        gap: 12,
        padding: "12px 14px",
        background: "var(--surface-1)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-md)",
      }}
    >
      {/* Header: label + region segmented control (only when >1 endpoint). */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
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
          connect to server
        </span>
        {options.length > 1 && (
          // Segmented control — mirrors the global match-type filter
          // (components/MatchTypeFilter.jsx) so region selection reads the
          // same as every other pill row in the app.
          <div
            role="tablist"
            aria-label="connect endpoint"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              padding: 2,
              background: "var(--surface-1)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-md)",
            }}
          >
            {options.map((o) => (
              <RegionPill
                key={o.key}
                label={o.label}
                active={o.key === selected.key}
                onClick={() => chooseRegion(o.key)}
              />
            ))}
          </div>
        )}
      </div>

      {/* Body: the console connect string + matching join / copy actions.
          `join` is the steam://connect deep link (Steam launches CS2 and
          auto-connects); `copy` is the reliable fallback for setups where
          the protocol handler misbehaves. */}
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <code
          style={{
            flex: 1,
            minWidth: 0,
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-1)",
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
          title={selected.connect}
        >
          {selected.connect}
        </code>
        <Button
          as="a"
          href={joinUrl}
          variant="secondary"
          size="sm"
          title="open in Steam and connect"
          style={{ textDecoration: "none", flexShrink: 0 }}
        >
          join
        </Button>
        <Button variant="secondary" size="sm" onClick={copy} style={{ flexShrink: 0 }}>
          {copied ? "copied" : "copy"}
        </Button>
      </div>
    </div>
  );
}

function RegionPill({ label, active, onClick }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      style={{
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        padding: "5px 10px",
        border: "none",
        borderRadius: "var(--radius-sm)",
        background: active ? "var(--surface-3)" : "transparent",
        color: active ? "var(--fg-1)" : "var(--fg-3)",
        cursor: "pointer",
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
    >
      {label}
    </button>
  );
}

// One source of truth: header label + tooltip + sort key + cell renderer.
// Labels mirror Scoreboard.jsx + Players.jsx (PR / IHR / matches / win%).
// `width` drives the colgroup + table-layout:fixed so columns line up across
// the Team A / Team B tables.
const TEAMS_COLUMNS = [
  { key: "player", label: "player", align: "left", width: null,
    title: "click to sort by display name",
    valueOf: (p) => (p.display_name ?? p.alias ?? "").toLowerCase(),
    fmt: (p) => <PlayerName player={p} /> },

  { key: "pr", label: "PR", align: "left", width: 100,
    title: "current Premier Rating — latest known value (all-time)",
    valueOf: (p) => p.premier_rating ?? -1,
    fmt: (p) => <CsRatingBadge rating={p.premier_rating} /> },

  { key: "ihr", label: "IHR", align: "left", width: 100,
    title: "current inhouse rating for this lobby's season",
    valueOf: (p) => p.rating ?? -1,
    fmt: (p) => <InhouseRatingBadge rating={p.rating} /> },

  { key: "matches", label: "matches", width: 90,
    title: "lifetime inhouse matches played",
    valueOf: (p) => p.inhouse_matches_count ?? 0,
    fmt: (p) => p.inhouse_matches_count ?? 0 },

  { key: "win_percent", label: "win%", width: 80,
    title: "lifetime inhouse win rate (ties excluded)",
    valueOf: (p) => p.inhouse_winrate ?? -1,
    fmt: (p) => (p.inhouse_winrate == null ? "—" : `${Math.round(p.inhouse_winrate)}%`) },
];

function TeamCard({ label, players, sortParamKey }) {
  const sort = useSort({ key: "ihr", direction: "desc", paramKey: sortParamKey });
  const sortedPlayers = useMemo(
    () => sort.apply(players, TEAMS_COLUMNS),
    [players, sort.key, sort.direction],
  );
  return (
    <Card padded={false}>
      <div
        style={{
          display: "flex",
          alignItems: "baseline",
          justifyContent: "space-between",
          padding: "12px 18px",
          borderBottom: "1px solid var(--border)",
          gap: 12,
        }}
      >
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            fontWeight: 600,
            color: "var(--fg-1)",
            textTransform: "uppercase",
            letterSpacing: "0.1em",
          }}
        >
          {label}
        </span>
      </div>
      <div style={{ overflowX: "auto" }}>
        <table
          style={{
            width: "100%",
            borderCollapse: "collapse",
            tableLayout: "fixed",
            minWidth: 560,
          }}
        >
          <colgroup>
            {TEAMS_COLUMNS.map((c) => (
              <col key={c.key} style={c.width ? { width: c.width } : undefined} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {TEAMS_COLUMNS.map((c) => (
                <SortHeader
                  key={c.key}
                  column={c}
                  sort={sort}
                  align={c.align ?? "right"}
                />
              ))}
            </tr>
          </thead>
          <tbody>
            {sortedPlayers.map((p, i) => {
              const last = i === sortedPlayers.length - 1;
              const bb = last ? "none" : "1px solid var(--border)";
              return (
                <tr key={p.steam_id}>
                  {TEAMS_COLUMNS.map((c) => (
                    <td
                      key={c.key}
                      style={c.align === "left" ? cell(bb) : cellMono(bb)}
                    >
                      {c.fmt(p)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function cell(bb) {
  return {
    padding: "8px 12px",
    fontSize: 13,
    color: "var(--fg-1)",
    borderBottom: bb,
  };
}

function cellMono(bb, color = "var(--fg-1)") {
  return {
    padding: "8px 10px",
    fontFamily: "var(--font-mono)",
    fontVariantNumeric: "tabular-nums",
    fontSize: 12,
    color,
    borderBottom: bb,
    textAlign: "right",
    whiteSpace: "nowrap",
  };
}
