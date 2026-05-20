// Admin — registered players, fetch config, backfill, reparse, ingest status.
// Mirrors the design kit's Admin.jsx chrome (Cards + section labels +
// kv strips) while keeping every existing data hook from queries.js.

import { useState } from "react";
import {
  useAdminPlayers,
  useAdminStatus,
  useAdminConfig,
  useAddPlayer,
  usePatchPlayer,
  usePatchConfig,
  useStartBackfill,
  useBackfillJobs,
  useReparseAll,
  useCancelReparses,
} from "../api/queries.js";
import { Card, CardLabel } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { Button } from "../components/ui/Button.jsx";
import { Chip } from "../components/ui/Chip.jsx";
import { Icon } from "../components/ui/Icon.jsx";
import { ErrorBox, Loading } from "../components/Loading.jsx";
import { fmtDateTime, fmtRelativeTime, displayName } from "../lib/format.js";

export function Admin() {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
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
          admin
        </h1>
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-3)",
            marginTop: 4,
          }}
        >
          steam openid · steamid allow-list · only writes are gated · reads are public
        </div>
      </div>

      <PlayersPanel />

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
        <StatusPanel />
        <BackfillPanel />
      </div>

      <PerFriendPollPanel />
      <ReparsePanel />
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Players
// ─────────────────────────────────────────────────────────────────────────

function PlayersPanel() {
  const players = useAdminPlayers();
  const add = useAddPlayer();
  const patch = usePatchPlayer();
  const [steamIdInput, setSteamIdInput] = useState("");
  const [aliasInput, setAliasInput] = useState("");
  const [editing, setEditing] = useState({});

  if (players.isLoading) return <Loading label="loading players…" />;
  if (players.isError) return <ErrorBox error={players.error} />;

  return (
    <Card padded={false}>
      <SectionLabel
        title="registered players"
        right={`${players.data.length} on allow-list · ${players.data.filter((p) => p.is_active).length} active`}
      />
      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            {["player", "steamid", "alias", "friend", "last match", "actions"].map((h, i) => (
              <th
                key={h}
                style={{
                  textAlign: i === 0 ? "left" : i >= 3 ? "right" : "left",
                  padding: "8px 14px",
                  fontFamily: "var(--font-mono)",
                  fontSize: 10,
                  color: "var(--fg-3)",
                  textTransform: "uppercase",
                  letterSpacing: "0.08em",
                  fontWeight: 500,
                  borderBottom: "1px solid var(--border)",
                }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {players.data.map((p, i) => {
            const draft = editing[p.steam_id] ?? {};
            const last = i === players.data.length - 1;
            const bb = last ? "none" : "1px solid var(--border)";
            return (
              <tr key={p.steam_id}>
                <td style={cell(bb)}>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <Avatar player={p} size={26} />
                    <span style={{ fontSize: 13, color: "var(--fg-1)" }}>{displayName(p)}</span>
                    {p.is_admin && <Chip tone="accent">admin</Chip>}
                  </div>
                </td>
                <td style={cellMono(bb)}>{p.steam_id}</td>
                <td style={cellMono(bb)}>
                  <input
                    value={draft.alias ?? p.alias ?? ""}
                    onChange={(e) =>
                      setEditing({ ...editing, [p.steam_id]: { alias: e.target.value } })
                    }
                    style={{
                      background: "var(--surface-2)",
                      border: "1px solid var(--border)",
                      borderRadius: "var(--radius-xs)",
                      color: "var(--fg-1)",
                      fontFamily: "var(--font-mono)",
                      fontSize: 12,
                      padding: "4px 8px",
                      width: 140,
                      outline: "none",
                    }}
                  />
                </td>
                <td style={{ ...cell(bb), textAlign: "right" }}>
                  <StatusPill active={p.is_active} friend={p.is_friend} />
                </td>
                <td style={{ ...cellMono(bb), textAlign: "right", color: "var(--fg-2)" }}>
                  {p.last_match_played_at ? (
                    fmtRelativeTime(p.last_match_played_at)
                  ) : (
                    <span style={{ color: "var(--fg-3)" }}>—</span>
                  )}
                </td>
                <td style={{ ...cell(bb), textAlign: "right" }}>
                  <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        patch.mutate({
                          steamId: p.steam_id,
                          payload: { alias: draft.alias ?? p.alias ?? "" },
                        })
                      }
                      disabled={draft.alias === undefined}
                    >
                      save
                    </Button>
                    <Button
                      variant={p.is_friend ? "danger" : "secondary"}
                      size="sm"
                      onClick={() =>
                        patch.mutate({
                          steamId: p.steam_id,
                          payload: { is_friend: !p.is_friend },
                        })
                      }
                    >
                      {p.is_friend ? "unmark" : "mark friend"}
                    </Button>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          if (!steamIdInput.trim()) return;
          await add.mutateAsync({
            steam_id_or_url: steamIdInput.trim(),
            alias: aliasInput.trim() || null,
          });
          setSteamIdInput("");
          setAliasInput("");
        }}
        style={{
          padding: 14,
          borderTop: "1px solid var(--border)",
          display: "flex",
          gap: 8,
          flexWrap: "wrap",
        }}
      >
        <input
          value={steamIdInput}
          onChange={(e) => setSteamIdInput(e.target.value)}
          placeholder="paste steamid64 or https://steamcommunity.com/profiles/…"
          style={{
            flex: 1,
            minWidth: 280,
            background: "var(--surface-2)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-xs)",
            color: "var(--fg-1)",
            fontFamily: "var(--font-sans)",
            fontSize: 13,
            padding: "8px 12px",
            outline: "none",
          }}
        />
        <input
          value={aliasInput}
          onChange={(e) => setAliasInput(e.target.value)}
          placeholder="optional alias"
          style={{
            width: 180,
            background: "var(--surface-2)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-xs)",
            color: "var(--fg-1)",
            fontFamily: "var(--font-sans)",
            fontSize: 13,
            padding: "8px 12px",
            outline: "none",
          }}
        />
        <Button variant="primary" type="submit" disabled={!steamIdInput.trim() || add.isPending}>
          <Icon name="plus" size={12} />
          add player
        </Button>
        {add.isError && (
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--negative)",
              alignSelf: "center",
            }}
          >
            {add.error?.message ?? "failed"}
          </span>
        )}
      </form>
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Match-fetch config
// ─────────────────────────────────────────────────────────────────────────

function StatusPanel() {
  const status = useAdminStatus();
  const config = useAdminConfig();
  const patchConfig = usePatchConfig();
  const [interval, setInterval] = useState("");

  if (status.isLoading || config.isLoading) return <Loading label="loading status…" />;
  if (status.isError) return <ErrorBox error={status.error} />;

  const s = status.data;

  return (
    <Card>
      <CardLabel>match-fetch config</CardLabel>
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
          <KV
            label="last poll"
            value={s.last_poll_at ? fmtRelativeTime(s.last_poll_at) : "never"}
          />
          <KV
            label="next eta"
            value={s.next_poll_eta ? fmtRelativeTime(s.next_poll_eta) : "—"}
          />
          <KV label="fetch interval" value={`${s.match_fetch_interval_seconds}s`} />
          <KV
            label="last poll iso"
            value={s.last_poll_at ? fmtDateTime(s.last_poll_at) : "—"}
            mute
          />
        </div>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const n = Number(interval);
            if (!Number.isFinite(n) || n < 30 || n > 3600) return;
            await patchConfig.mutateAsync({ match_fetch_interval_seconds: n });
            setInterval("");
          }}
          style={{ display: "flex", gap: 6, alignItems: "center" }}
        >
          <input
            type="number"
            min={30}
            max={3600}
            placeholder="seconds (30–3600)"
            value={interval}
            onChange={(e) => setInterval(e.target.value)}
            style={{
              flex: 1,
              background: "var(--surface-2)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-xs)",
              color: "var(--fg-1)",
              fontFamily: "var(--font-mono)",
              fontSize: 12,
              padding: "6px 10px",
              outline: "none",
            }}
          />
          <Button variant="secondary" size="sm" type="submit" disabled={!interval || patchConfig.isPending}>
            apply
          </Button>
        </form>
      </div>
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Backfill
// ─────────────────────────────────────────────────────────────────────────

function BackfillPanel() {
  const players = useAdminPlayers();
  const start = useStartBackfill();
  const jobs = useBackfillJobs();
  const [selected, setSelected] = useState([]);
  const [days, setDays] = useState(14);

  const friends = players.data?.filter((p) => p.is_friend) ?? [];

  return (
    <Card>
      <CardLabel>manual backfill</CardLabel>
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div>
          <Eyebrow>backfill for</Eyebrow>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
            {friends.map((f) => {
              const on = selected.includes(f.steam_id);
              return (
                <button
                  key={f.steam_id}
                  type="button"
                  onClick={() =>
                    setSelected(on ? selected.filter((s) => s !== f.steam_id) : [...selected, f.steam_id])
                  }
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "5px 10px 5px 6px",
                    background: on ? "var(--accent)" : "var(--surface-2)",
                    border: "1px solid " + (on ? "var(--accent)" : "var(--border)"),
                    borderRadius: "var(--radius-pill)",
                    color: on ? "var(--on-accent)" : "var(--fg-1)",
                    fontFamily: "var(--font-sans)",
                    fontSize: 12,
                    cursor: "pointer",
                  }}
                >
                  <Avatar player={f} size={18} />
                  {displayName(f)}
                </button>
              );
            })}
          </div>
        </div>
        <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <Eyebrow>window</Eyebrow>
          <select
            value={String(days)}
            onChange={(e) => setDays(Number(e.target.value))}
            style={{
              appearance: "none",
              WebkitAppearance: "none",
              background: "var(--surface-2)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-xs)",
              color: "var(--fg-1)",
              fontFamily: "var(--font-mono)",
              fontSize: 12,
              padding: "6px 10px",
              cursor: "pointer",
              outline: "none",
              width: 200,
            }}
          >
            <option value="7">last 7 days</option>
            <option value="14">last 14 days</option>
            <option value="30">last 30 days</option>
          </select>
        </label>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <Button
            variant="primary"
            size="sm"
            onClick={() =>
              start.mutate({
                friends: selected.map((s) => Number(s)),
                days,
              })
            }
            disabled={selected.length === 0 || start.isPending}
          >
            backfill now
          </Button>
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
            }}
          >
            valve keeps demos ~8 days; older backfill yields metadata only
          </span>
        </div>

        {start.isError && (
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--negative)",
            }}
          >
            {start.error?.message ?? "backfill failed"}
          </div>
        )}

        {jobs.data?.length > 0 && (
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12 }}>
            <Eyebrow>recent jobs</Eyebrow>
            <table style={{ width: "100%", borderCollapse: "collapse", marginTop: 6 }}>
              <tbody>
                {jobs.data.slice(0, 5).map((j) => (
                  <tr key={j.id}>
                    <td
                      style={{
                        padding: "4px 0",
                        fontFamily: "var(--font-mono)",
                        fontSize: 11,
                        color: "var(--fg-3)",
                      }}
                    >
                      {j.id.slice(0, 8)}
                    </td>
                    <td
                      style={{
                        padding: "4px 8px",
                        fontFamily: "var(--font-mono)",
                        fontSize: 11,
                        color: "var(--fg-2)",
                      }}
                    >
                      {fmtRelativeTime(j.started_at)}
                    </td>
                    <td
                      style={{
                        padding: "4px 0",
                        fontFamily: "var(--font-mono)",
                        fontSize: 11,
                        color: j.finished_at ? "var(--positive)" : "var(--warning)",
                      }}
                    >
                      {j.finished_at ? "done" : "running"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Per-friend last poll
// ─────────────────────────────────────────────────────────────────────────

function PerFriendPollPanel() {
  const status = useAdminStatus();
  if (status.isLoading) return null;
  if (status.isError) return null;
  const s = status.data;
  if (!s.friends?.length) return null;

  return (
    <Card padded={false}>
      <SectionLabel title="per-friend last poll" />
      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            {["friend", "when", "status", "new matches", "error"].map((h, i) => (
              <th
                key={h}
                style={{
                  textAlign: i === 0 ? "left" : i >= 3 ? "right" : "left",
                  padding: "8px 14px",
                  fontFamily: "var(--font-mono)",
                  fontSize: 10,
                  color: "var(--fg-3)",
                  textTransform: "uppercase",
                  letterSpacing: "0.08em",
                  fontWeight: 500,
                  borderBottom: "1px solid var(--border)",
                }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {s.friends.map((f, i) => {
            const last = i === s.friends.length - 1;
            const bb = last ? "none" : "1px solid var(--border)";
            return (
              <tr key={f.steam_id}>
                <td style={cell(bb)}>{f.display_name || f.alias || f.steam_id}</td>
                <td style={cellMono(bb, "var(--fg-2)")}>
                  {f.last_tick_at ? fmtRelativeTime(f.last_tick_at) : "never"}
                </td>
                <td style={cell(bb)}>
                  {f.last_status === "ok" && <Chip tone="win">ok</Chip>}
                  {f.last_status === "error" && <Chip tone="loss">error</Chip>}
                  {!f.last_status && <span style={{ color: "var(--fg-3)" }}>—</span>}
                </td>
                <td style={{ ...cellMono(bb), textAlign: "right" }}>
                  {f.last_new_matches_count ?? "—"}
                </td>
                <td style={{ ...cellMono(bb, "var(--fg-3)"), textAlign: "right", fontSize: 11 }}>
                  {f.last_error_message ?? ""}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Reparse
// ─────────────────────────────────────────────────────────────────────────

function ReparsePanel() {
  const all = useReparseAll();
  const cancel = useCancelReparses();
  return (
    <Card>
      <CardLabel>reparse</CardLabel>
      <div
        style={{
          fontSize: 13,
          color: "var(--fg-2)",
          marginBottom: 12,
          lineHeight: 1.5,
        }}
      >
        queue every downloaded match for re-parse, or cancel any pending
        reparse jobs. the parser worker picks queued matches up at its own pace
        via skip-locked.
      </div>
      <div style={{ display: "flex", gap: 8 }}>
        <Button variant="secondary" size="sm" onClick={() => all.mutate()} disabled={all.isPending}>
          reparse everything
        </Button>
        <Button variant="danger" size="sm" onClick={() => cancel.mutate()} disabled={cancel.isPending}>
          cancel pending
        </Button>
      </div>
      {all.isSuccess && (
        <div
          style={{
            marginTop: 8,
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
          }}
        >
          queued {all.data.matches_queued} matches.
        </div>
      )}
      {cancel.isSuccess && (
        <div
          style={{
            marginTop: 8,
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
          }}
        >
          cancelled {cancel.data.cancelled} matches.
        </div>
      )}
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Helpers
// ─────────────────────────────────────────────────────────────────────────

function SectionLabel({ title, right }) {
  return (
    <div
      style={{
        padding: "14px 18px",
        borderBottom: "1px solid var(--border)",
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
      }}
    >
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {title}
      </span>
      {right && (
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
          }}
        >
          {right}
        </span>
      )}
    </div>
  );
}

function Eyebrow({ children }) {
  return (
    <div
      style={{
        fontFamily: "var(--font-mono)",
        fontSize: 10,
        color: "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
      }}
    >
      {children}
    </div>
  );
}

function KV({ label, value, mute }) {
  return (
    <div>
      <Eyebrow>{label}</Eyebrow>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 13,
          fontVariantNumeric: "tabular-nums",
          color: mute ? "var(--fg-3)" : "var(--fg-1)",
          marginTop: 2,
        }}
      >
        {value}
      </div>
    </div>
  );
}

function StatusPill({ active, friend }) {
  if (!friend) {
    return (
      <span
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 6,
          padding: "3px 10px",
          borderRadius: 999,
          border: "1px solid var(--border)",
          fontFamily: "var(--font-sans)",
          fontSize: 11,
          color: "var(--fg-3)",
        }}
      >
        <span style={{ width: 6, height: 6, borderRadius: 999, background: "var(--fg-3)" }} />
        guest
      </span>
    );
  }
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "3px 10px",
        borderRadius: 999,
        border: "1px solid var(--border)",
        fontFamily: "var(--font-sans)",
        fontSize: 11,
      }}
    >
      <span
        style={{
          width: 6,
          height: 6,
          borderRadius: 999,
          background: active ? "var(--positive)" : "var(--fg-3)",
        }}
      />
      <span style={{ color: active ? "var(--fg-1)" : "var(--fg-3)" }}>
        {active ? "active" : "inactive"}
      </span>
    </span>
  );
}

function cell(bb, color = "var(--fg-1)") {
  return {
    padding: "12px 14px",
    borderBottom: bb,
    fontFamily: "var(--font-sans)",
    fontSize: 13,
    color,
  };
}

function cellMono(bb, color = "var(--fg-1)") {
  return {
    padding: "12px 14px",
    borderBottom: bb,
    fontFamily: "var(--font-mono)",
    fontVariantNumeric: "tabular-nums",
    fontSize: 12,
    color,
  };
}
