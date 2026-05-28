// Admin — registered players, fetch config, matches table, ingest status.
// Mirrors the design kit's Admin.jsx chrome (Cards + section labels +
// kv strips) while keeping every existing data hook from queries.js.

import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  useAdminPlayers,
  useAdminStatus,
  useAdminConfig,
  useAddPlayer,
  usePatchPlayer,
  usePatchConfig,
  useReparseSkipped,
  useAdminMatches,
  useParseMatch,
  useDeleteMatch,
  useTriggerIngestNow,
  useInhouseStatus,
  useInhouseLobbies,
  useBalance,
  useSetBalance,
} from "../api/queries.js";
import { Card, CardLabel } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { Button } from "../components/ui/Button.jsx";
import { Chip } from "../components/ui/Chip.jsx";
import { Icon } from "../components/ui/Icon.jsx";
import { ErrorBox, Loading } from "../components/Loading.jsx";
import { fmtDateTime, fmtRelativeTime, fmtCoins, displayName } from "../lib/format.js";
import { codecs, useQueryState } from "../lib/useQueryState.js";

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

      <StatusPanel />

      <InhousePanel />

      <LobbiesPanel />

      <PerFriendPollPanel />
      <MatchesPanel />
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Inhouse league
// ─────────────────────────────────────────────────────────────────────────

function InhousePanel() {
  const status = useInhouseStatus();
  const data = status.data;
  const isRunnable = data?.is_inhouse_runnable === true;
  const activeSeason = data?.active_season ?? null;
  const inFlight = data?.in_flight_lobby_id ?? null;

  const newLobbyDisabled = !isRunnable || activeSeason == null;
  const newLobbyTooltip =
    !isRunnable
      ? "inhouse not runnable — missing RCON / matchzy / public-host env"
      : activeSeason == null
        ? "no active season — start one from /admin/inhouse/seasons first"
        : undefined;

  return (
    <Card>
      <CardLabel>inhouse league</CardLabel>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: 16,
          alignItems: "stretch",
        }}
      >
        <Link
          to="/admin/inhouse/seasons"
          style={{
            display: "block",
            padding: 14,
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-md)",
            background: "var(--surface-1)",
            textDecoration: "none",
            color: "inherit",
            transition: "background var(--dur-fast) var(--ease-out)",
          }}
          onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
          onMouseLeave={(e) => (e.currentTarget.style.background = "var(--surface-1)")}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Icon name="calendar" size={14} style={{ color: "var(--fg-3)" }} />
            <span style={{ fontSize: 14, color: "var(--fg-1)" }}>seasons</span>
          </div>
          <div style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)", marginTop: 6 }}>
            {activeSeason
              ? `active: season ${activeSeason.id}`
              : "no active season"}
          </div>
        </Link>

        <div
          title={newLobbyTooltip}
          style={{
            padding: 14,
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-md)",
            background: newLobbyDisabled ? "var(--surface-1)" : "var(--surface-1)",
            opacity: newLobbyDisabled ? 0.5 : 1,
            position: "relative",
          }}
        >
          {!newLobbyDisabled ? (
            <Link
              to="/admin/inhouse/lobbies/new"
              style={{
                display: "block",
                color: "inherit",
                textDecoration: "none",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Icon name="bolt" size={14} style={{ color: "var(--accent)" }} />
                <span style={{ fontSize: 14, color: "var(--fg-1)" }}>new lobby</span>
              </div>
              <div style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)", marginTop: 6 }}>
                draft ten friends · launch cs2-server
              </div>
            </Link>
          ) : (
            <>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Icon name="bolt" size={14} style={{ color: "var(--fg-3)" }} />
                <span style={{ fontSize: 14, color: "var(--fg-3)" }}>new lobby</span>
              </div>
              <div style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)", marginTop: 6 }}>
                {newLobbyTooltip}
              </div>
            </>
          )}
        </div>
      </div>
      {inFlight != null && (
        <div style={{ marginTop: 12 }}>
          <Link
            to={`/inhouse/lobbies/${inFlight}`}
            style={{ fontSize: 12, color: "var(--accent)" }}
          >
            lobby {inFlight} in flight — open →
          </Link>
        </div>
      )}
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Inhouse lobbies (recent + in-flight)
// ─────────────────────────────────────────────────────────────────────────

const LOBBY_STATUS_TONE = {
  pending: "neutral",
  live: "positive",
  complete: "neutral",
  cancelled: "loss",
};

function LobbiesPanel() {
  const lobbies = useInhouseLobbies({ limit: 10 });
  const items = lobbies.data?.items ?? [];

  return (
    <Card padded={false}>
      <SectionLabel
        title="inhouse lobbies"
        right={
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
            {items.length} recent
          </span>
        }
      />
      {lobbies.isLoading ? (
        <Loading label="loading lobbies…" />
      ) : lobbies.isError ? (
        <ErrorBox error={lobbies.error} />
      ) : items.length === 0 ? (
        <div
          style={{
            padding: "16px 14px",
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-3)",
            textAlign: "center",
          }}
        >
          no lobbies yet — start one from the inhouse league panel above.
        </div>
      ) : (
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr>
              {["id", "season", "status", "map", "created", "ended", "match"].map((h, i, arr) => (
                <th
                  key={h}
                  style={{
                    textAlign: i === arr.length - 1 ? "right" : "left",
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
            {items.map((l, i) => {
              const last = i === items.length - 1;
              const bb = last ? "none" : "1px solid var(--border)";
              return (
                <tr key={l.id}>
                  <td style={cellMono(bb)}>
                    <Link to={`/inhouse/lobbies/${l.id}`} style={{ color: "var(--accent)" }}>
                      #{l.id}
                    </Link>
                  </td>
                  <td style={cellMono(bb)}>season {l.season_id}</td>
                  <td style={cell(bb)}>
                    <Chip tone={LOBBY_STATUS_TONE[l.status] || "neutral"}>{l.status}</Chip>
                  </td>
                  <td style={cell(bb)}>
                    {l.map ? l.map.replace(/^de_/, "") : <span style={{ color: "var(--fg-3)" }}>—</span>}
                  </td>
                  <td style={cellMono(bb, "var(--fg-2)")}>{fmtRelativeTime(l.created_at)}</td>
                  <td style={cellMono(bb, "var(--fg-2)")}>
                    {l.ended_at ? fmtRelativeTime(l.ended_at) : <span style={{ color: "var(--fg-3)" }}>—</span>}
                  </td>
                  <td style={{ ...cellMono(bb), textAlign: "right" }}>
                    {l.match_id ? (
                      <Link to={`/match/${l.match_id}`} style={{ color: "var(--accent)" }}>
                        open →
                      </Link>
                    ) : (
                      <span style={{ color: "var(--fg-3)" }}>—</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Players
// ─────────────────────────────────────────────────────────────────────────

const PLAYERS_PAGE_SIZE = 10;

function PlayersPanel() {
  const [debouncedQ, setDebouncedQ] = useQueryState("ap_q", "");
  const [friendFilter, setFriendFilter] = useQueryState("ap_friend", ""); // "" | "true" | "false"
  const [page, setPage] = useQueryState("ap_page", 0, codecs.number);
  // Local raw input. Seeded from the URL so a shared link with ?ap_q=… both
  // shows the value in the box AND drives the debounced fetch.
  const [searchInput, setSearchInput] = useState(debouncedQ);

  // Debounce search input so we don't hammer the backend with every keystroke.
  // Only flips the URL once the user stops typing. We deliberately call ONE
  // URL setter here; pairing two `useQueryState` setters in the same tick
  // makes them clobber each other because react-router's `setSearchParams`
  // reads `prev` from a ref that doesn't refresh until the next render.
  useEffect(() => {
    const t = setTimeout(() => {
      if (searchInput !== debouncedQ) {
        setDebouncedQ(searchInput);
      }
    }, 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchInput]);

  // Reset paging on filter/search changes — runs in a render after the URL
  // setter above, so the two navigations no longer race. First-render skip
  // preserves deep links like ?ap_q=foo&ap_page=3.
  const isFirstFilterRender = useRef(true);
  useEffect(() => {
    if (isFirstFilterRender.current) {
      isFirstFilterRender.current = false;
      return;
    }
    setPage(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedQ, friendFilter]);

  const players = useAdminPlayers({
    q: debouncedQ,
    is_friend: friendFilter,
    limit: PLAYERS_PAGE_SIZE,
    offset: page * PLAYERS_PAGE_SIZE,
  });
  const add = useAddPlayer();
  const patch = usePatchPlayer();
  const [steamIdInput, setSteamIdInput] = useState("");
  const [aliasInput, setAliasInput] = useState("");
  const [editing, setEditing] = useState({});

  if (players.isLoading) return <Loading label="loading players…" />;
  if (players.isError) return <ErrorBox error={players.error} />;

  const total = players.data?.total ?? 0;
  const items = players.data?.items ?? [];
  const totalPages = Math.max(1, Math.ceil(total / PLAYERS_PAGE_SIZE));

  return (
    <Card padded={false}>
      <SectionLabel
        title="registered players"
        right={
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <FilterSelect
              label="friend"
              value={friendFilter}
              onChange={setFriendFilter}
              options={[
                { value: "true", label: "yes" },
                { value: "false", label: "no" },
              ]}
            />
            <input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="search name / steamid"
              style={{
                background: "var(--surface-2)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-xs)",
                color: "var(--fg-1)",
                fontFamily: "var(--font-mono)",
                fontSize: 11,
                padding: "4px 10px",
                width: 220,
                outline: "none",
              }}
            />
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
              {total} match{total === 1 ? "" : "es"}
            </span>
          </div>
        }
      />
      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            {["player", "steamid", "alias", "friend", "balance", "last match", "actions"].map((h, i) => (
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
          {items.map((p, i) => {
            const draft = editing[p.steam_id] ?? {};
            const last = i === items.length - 1;
            const bb = last ? "none" : "1px solid var(--border)";
            const savedAlias = (p.alias ?? "").trim();
            const draftAlias = draft.alias === undefined ? null : draft.alias.trim();
            const aliasUnchanged = draftAlias === null || draftAlias === savedAlias;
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
                <td style={{ ...cell(bb), textAlign: "right" }}>
                  {p.is_friend ? (
                    <BalanceControl steamId={p.steam_id} />
                  ) : (
                    <span style={{ color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 12 }}>—</span>
                  )}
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
                      onClick={async () => {
                        await patch.mutateAsync({
                          steamId: p.steam_id,
                          payload: { alias: draftAlias ?? "" },
                        });
                        setEditing((prev) => {
                          const next = { ...prev };
                          delete next[p.steam_id];
                          return next;
                        });
                      }}
                      disabled={aliasUnchanged || patch.isPending}
                    >
                      save
                    </Button>
                    {p.is_friend && (
                      <Button
                        variant={p.is_admin ? "danger" : "secondary"}
                        size="sm"
                        onClick={async () => {
                          try {
                            await patch.mutateAsync({
                              steamId: p.steam_id,
                              payload: { is_admin: !p.is_admin },
                            });
                          } catch (e) {
                            // Surfaces the last-admin guard (409) and any other failure.
                            alert(e?.message ?? "failed to update admin role");
                          }
                        }}
                      >
                        {p.is_admin ? "revoke admin" : "make admin"}
                      </Button>
                    )}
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
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "10px 14px",
          borderTop: "1px solid var(--border)",
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
        }}
      >
        <span>
          {total === 0
            ? "no players"
            : `${page * PLAYERS_PAGE_SIZE + 1}–${Math.min(
                (page + 1) * PLAYERS_PAGE_SIZE,
                total
              )} of ${total}`}
        </span>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setPage(Math.max(0, page - 1))}
            disabled={page === 0}
          >
            prev
          </Button>
          <span>
            page {page + 1} / {totalPages}
          </span>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setPage(Math.min(totalPages - 1, page + 1))}
            disabled={page >= totalPages - 1}
          >
            next
          </Button>
        </div>
      </div>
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
  const trigger = useTriggerIngestNow();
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
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Button
            variant="primary"
            size="sm"
            onClick={() => trigger.mutate()}
            disabled={trigger.isPending}
          >
            poll now
          </Button>
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: trigger.isSuccess
                ? "var(--positive)"
                : trigger.isError
                ? "var(--negative)"
                : "var(--fg-3)",
            }}
          >
            {trigger.isSuccess
              ? "woken — next tick imminent"
              : trigger.isError
              ? trigger.error?.message ?? "failed"
              : "skip the interval and run a tick now"}
          </span>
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
// Per-friend last poll
// ─────────────────────────────────────────────────────────────────────────

const FRIEND_POLL_PAGE_SIZE = 10;

function PerFriendPollPanel() {
  const status = useAdminStatus();
  const [page, setPage] = useState(0);
  if (status.isLoading) return null;
  if (status.isError) return null;
  const s = status.data;
  if (!s.friends?.length) return null;

  // Sort most-recently-polled first; never-polled go to the bottom. This
  // keeps the rows that need attention visible on page 1.
  const sorted = [...s.friends].sort((a, b) => {
    if (a.last_tick_at && b.last_tick_at) {
      return new Date(b.last_tick_at) - new Date(a.last_tick_at);
    }
    if (a.last_tick_at) return -1;
    if (b.last_tick_at) return 1;
    return 0;
  });
  const total = sorted.length;
  const totalPages = Math.max(1, Math.ceil(total / FRIEND_POLL_PAGE_SIZE));
  const clampedPage = Math.min(page, totalPages - 1);
  const start = clampedPage * FRIEND_POLL_PAGE_SIZE;
  const visible = sorted.slice(start, start + FRIEND_POLL_PAGE_SIZE);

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
          {visible.map((f) => {
            const bb = "1px solid var(--border)";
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
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "10px 14px",
          borderTop: "1px solid var(--border)",
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
        }}
      >
        <span>
          {total === 0
            ? "no friends"
            : `${start + 1}–${Math.min(start + FRIEND_POLL_PAGE_SIZE, total)} of ${total}`}
        </span>
        <div style={{ display: "flex", gap: 6 }}>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setPage(Math.max(0, clampedPage - 1))}
            disabled={clampedPage === 0}
          >
            prev
          </Button>
          <span style={{ alignSelf: "center" }}>
            page {clampedPage + 1} / {totalPages}
          </span>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setPage(Math.min(totalPages - 1, clampedPage + 1))}
            disabled={clampedPage >= totalPages - 1}
          >
            next
          </Button>
        </div>
      </div>
    </Card>
  );
}

// ─────────────────────────────────────────────────────────────────────────
// Matches (per-row parse / delete)
// ─────────────────────────────────────────────────────────────────────────

const PAGE_SIZE = 10;

function MatchesPanel() {
  const [downloadFilter, setDownloadFilter] = useQueryState("am_dl", "");
  const [analysisFilter, setAnalysisFilter] = useQueryState("am_an", "");
  const [debouncedQ, setDebouncedQ] = useQueryState("am_q", "");
  const [page, setPage] = useQueryState("am_page", 0, codecs.number);
  // Local raw input. Seeded from the URL so a shared link both populates the
  // box AND drives the debounced fetch.
  const [searchInput, setSearchInput] = useState(debouncedQ);

  // Debounce search input so we don't hammer the backend with every keystroke.
  // Only flips the URL once the user stops typing. Single URL setter inside
  // the timeout — see PlayersPanel comment above for the same-tick clobber.
  useEffect(() => {
    const t = setTimeout(() => {
      const next = searchInput.trim();
      if (next !== debouncedQ) {
        setDebouncedQ(next);
      }
    }, 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchInput]);

  // Reset paging on filter/search changes; first-render skip preserves
  // deep-linked ?am_q=foo&am_page=3.
  const isFirstFilterRender = useRef(true);
  useEffect(() => {
    if (isFirstFilterRender.current) {
      isFirstFilterRender.current = false;
      return;
    }
    setPage(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedQ, downloadFilter, analysisFilter]);

  const matches = useAdminMatches({
    download_status: downloadFilter,
    analysis_status: analysisFilter,
    q: debouncedQ,
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  });
  const parse = useParseMatch();
  const del = useDeleteMatch();
  const reparseSkipped = useReparseSkipped();
  const total = matches.data?.total ?? 0;
  const items = matches.data?.items ?? [];
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <Card padded={false}>
      <SectionLabel
        title="matches"
        right={
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="search match id"
              style={{
                background: "var(--surface-2)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-xs)",
                color: "var(--fg-1)",
                fontFamily: "var(--font-mono)",
                fontSize: 11,
                padding: "4px 10px",
                width: 180,
                outline: "none",
              }}
            />
            <FilterSelect
              label="download"
              value={downloadFilter}
              onChange={setDownloadFilter}
              options={["skipped", "queued", "downloading", "complete", "failed", "cancelled"]}
            />
            <FilterSelect
              label="analysis"
              value={analysisFilter}
              onChange={setAnalysisFilter}
              options={["skipped", "pending", "running", "complete", "failed", "cancelled"]}
            />
            <Button
              variant="secondary"
              size="sm"
              onClick={() => reparseSkipped.mutate()}
              disabled={reparseSkipped.isPending}
              title="Bulk-promote every download=skipped row to queued"
            >
              reparse skipped
              {reparseSkipped.isSuccess && (
                <span style={{ marginLeft: 6, color: "var(--fg-3)" }}>
                  ({reparseSkipped.data.matches_queued})
                </span>
              )}
            </Button>
          </div>
        }
      />
      {matches.isLoading ? (
        <Loading label="loading matches…" />
      ) : matches.isError ? (
        <ErrorBox error={matches.error} />
      ) : (
        <>
        <table style={{ width: "100%", borderCollapse: "collapse" }}>

          <thead>
            <tr>
              {["match id", "share code", "users", "type", "map", "played", "download", "analysis", "actions"].map((h, i, arr) => (
                <th
                  key={h}
                  style={{
                    textAlign: i === arr.length - 1 ? "right" : "left",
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
            {items.map((m) => (
              <tr key={m.match_id}>
                <td
                  style={{
                    padding: "8px 14px",
                    fontFamily: "var(--font-mono)",
                    fontSize: 11,
                    color: "var(--fg-2)",
                    maxWidth: 180,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                  title={m.match_id}
                >
                  {m.match_id}
                </td>
                <td
                  style={{
                    padding: "8px 14px",
                    fontFamily: "var(--font-mono)",
                    fontSize: 11,
                    color: "var(--fg-2)",
                    maxWidth: 220,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                  title={m.share_code || ""}
                >
                  {m.share_code || <em style={{ color: "var(--fg-3)" }}>(none)</em>}
                </td>
                <td style={{ padding: "8px 14px" }}>
                  <MatchFriends friends={m.friends} />
                </td>
                <td style={{ padding: "8px 14px", fontSize: 12 }}>{m.match_type || "—"}</td>
                <td style={{ padding: "8px 14px", fontSize: 12 }}>{m.map}</td>
                <td
                  style={{
                    padding: "8px 14px",
                    fontFamily: "var(--font-mono)",
                    fontSize: 11,
                    color: "var(--fg-2)",
                  }}
                >
                  {fmtRelativeTime(m.played_at)}
                </td>
                <td style={{ padding: "8px 14px" }}>
                  <StatusChip status={m.download_status} />
                </td>
                <td style={{ padding: "8px 14px" }}>
                  <StatusChip status={m.analysis_status} />
                </td>
                <td style={{ padding: "8px 14px", textAlign: "right" }}>
                  <div style={{ display: "inline-flex", gap: 6 }}>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => parse.mutate(m.match_id)}
                      disabled={parse.isPending}
                    >
                      parse
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => {
                        if (confirm(`delete match ${m.match_id}? cascades to events/stats.`)) {
                          del.mutate(m.match_id);
                        }
                      }}
                      disabled={del.isPending}
                    >
                      delete
                    </Button>
                  </div>
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td
                  colSpan={9}
                  style={{
                    padding: "16px 14px",
                    fontFamily: "var(--font-mono)",
                    fontSize: 12,
                    color: "var(--fg-3)",
                    textAlign: "center",
                  }}
                >
                  no matches yet
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "10px 14px",
            borderTop: "1px solid var(--border)",
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
          }}
        >
          <span>
            {total === 0
              ? "no matches"
              : `${page * PAGE_SIZE + 1}–${Math.min(
                  (page + 1) * PAGE_SIZE,
                  total
                )} of ${total}`}
          </span>
          <div style={{ display: "flex", gap: 6 }}>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setPage(Math.max(0, page - 1))}
              disabled={page === 0}
            >
              prev
            </Button>
            <span style={{ alignSelf: "center" }}>
              page {page + 1} / {totalPages}
            </span>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setPage(Math.min(totalPages - 1, page + 1))}
              disabled={page >= totalPages - 1}
            >
              next
            </Button>
          </div>
        </div>
        </>
      )}
      {(parse.isError || del.isError) && (
        <div
          style={{
            padding: "8px 14px",
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--negative)",
          }}
        >
          {parse.error?.message || del.error?.message}
        </div>
      )}
    </Card>
  );
}

function MatchFriends({ friends }) {
  if (!friends?.length) {
    return <span style={{ color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 11 }}>—</span>;
  }
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
      {friends.map((f) => (
        <span
          key={f.steam_id}
          title={f.steam_id}
          style={{ display: "inline-flex", alignItems: "center", gap: 5 }}
        >
          <Avatar player={f} size={18} />
          <span style={{ fontSize: 12, color: "var(--fg-1)" }}>{displayName(f)}</span>
        </span>
      ))}
    </div>
  );
}

function FilterSelect({ label, value, onChange, options }) {
  const normalized = options.map((o) =>
    typeof o === "string" ? { value: o, label: o } : o
  );
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      style={{
        appearance: "none",
        WebkitAppearance: "none",
        background: "var(--surface-2)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-xs)",
        color: "var(--fg-1)",
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        padding: "4px 8px",
        cursor: "pointer",
      }}
    >
      <option value="">{label}: all</option>
      {normalized.map((o) => (
        <option key={o.value} value={o.value}>
          {label}: {o.label}
        </option>
      ))}
    </select>
  );
}

function StatusChip({ status }) {
  const color =
    status === "complete"
      ? "var(--positive)"
      : status === "failed"
      ? "var(--negative)"
      : status === "cancelled"
      ? "var(--fg-3)"
      : "var(--warning)";
  return (
    <span
      style={{
        display: "inline-block",
        padding: "2px 8px",
        background: "var(--surface-2)",
        border: "1px solid " + color,
        borderRadius: "var(--radius-pill)",
        color,
        fontFamily: "var(--font-mono)",
        fontSize: 10,
        textTransform: "uppercase",
        letterSpacing: "0.06em",
      }}
    >
      {status}
    </span>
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

function BalanceControl({ steamId }) {
  const balance = useBalance(steamId);
  const setBalance = useSetBalance();
  const [val, setVal] = useState("");
  const current = balance.data?.balance; // cents
  const dollars = Number(val);
  const targetCents = Math.round(dollars * 100);
  const changed = val !== "" && Number.isFinite(dollars) && dollars >= 0 && targetCents !== current;
  return (
    <div style={{ display: "flex", gap: 6, justifyContent: "flex-end", alignItems: "center" }}>
      <input
        type="number"
        min={0}
        step="0.01"
        value={val}
        placeholder={current != null ? fmtCoins(current) : "—"}
        onChange={(e) => setVal(e.target.value)}
        style={{
          background: "var(--surface-2)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-xs)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          padding: "4px 8px",
          width: 80,
          outline: "none",
          textAlign: "right",
        }}
      />
      <Button
        variant="secondary"
        size="sm"
        disabled={!changed || setBalance.isPending}
        onClick={async () => {
          await setBalance.mutateAsync({ steamId, balance: targetCents });
          setVal("");
        }}
      >
        set
      </Button>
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
