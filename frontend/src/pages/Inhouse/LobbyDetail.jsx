// `/inhouse/lobbies/:id` — shared lobby page.
//
// Top-level route (NOT under /admin/) because non-admin selected players
// need to see the connect string. Cancel is admin-only.
//
// Connect-info gating happens at the API layer (server_password is null
// in the response unless viewer is admin OR selected). We just render
// what the API gave us.

import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  useCancelInhouseLobby,
  useCurrentUser,
  useInhouseLobby,
} from "../../api/queries.js";
import { Card, CardLabel } from "../../components/ui/Card.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { Chip } from "../../components/ui/Chip.jsx";
import { Avatar } from "../../components/ui/Avatar.jsx";
import { ErrorBox, Loading } from "../../components/Loading.jsx";
import { displayName, fmtRelativeTime } from "../../lib/format.js";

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
  const lobby = useInhouseLobby(id);
  const me = useCurrentUser();
  const cancelMut = useCancelInhouseLobby();
  const [confirmCancel, setConfirmCancel] = useState(false);

  if (lobby.isLoading) return <Loading label="loading lobby…" />;
  if (lobby.isError) return <ErrorBox error={lobby.error} />;
  if (!lobby.data) return null;

  const data = lobby.data;
  const isAdmin = me.data?.is_admin === true;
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
      />
      {cancelMut.error && <ErrorBox error={cancelMut.error} />}

      <Card>
        <CardLabel>teams</CardLabel>
        <div style={{ display: "grid", gridTemplateColumns: "1fr auto 1fr", gap: 0 }}>
          <TeamColumn label="Team A" players={data.team_a} />
          <div
            aria-hidden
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
          <TeamColumn label="Team B" players={data.team_b} align="right" />
        </div>
      </Card>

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
}) {
  const canCancel = isAdmin && lobby.status !== "complete" && !cancelled;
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
            <span>{lobby.map}</span>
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
        <Chip tone={STATUS_TONE[lobby.status] || "neutral"}>{lobby.status}</Chip>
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

      {lobby.connect && !cancelled && (
        <ConnectStrip connect={lobby.connect} />
      )}
    </Card>
  );
}

function ConnectStrip({ connect }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(connect);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard may be denied — user can still select manually */
    }
  };
  return (
    <div
      style={{
        marginTop: 14,
        display: "flex",
        alignItems: "center",
        gap: 8,
        padding: "8px 10px",
        background: "var(--surface-1)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-sm)",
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
        connect
      </span>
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
        title={connect}
      >
        {connect}
      </code>
      <Button variant="secondary" size="sm" onClick={copy}>
        {copied ? "copied" : "copy"}
      </Button>
    </div>
  );
}

function TeamColumn({ label, players, align }) {
  return (
    <div style={{ padding: "0 8px", textAlign: align === "right" ? "right" : "left" }}>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
          marginBottom: 8,
        }}
      >
        {label}
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {players.map((p) => (
          <Link
            key={p.steam_id}
            to={`/players/${p.steam_id}`}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              padding: "4px 0",
              textDecoration: "none",
              color: "inherit",
              justifyContent: align === "right" ? "flex-end" : "flex-start",
            }}
          >
            <Avatar player={p} size={22} />
            <span style={{ fontSize: 13, color: "var(--fg-1)" }}>{displayName(p)}</span>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
              {p.rating != null ? `★ ${p.rating}` : "★ —"}
            </span>
          </Link>
        ))}
      </div>
    </div>
  );
}
