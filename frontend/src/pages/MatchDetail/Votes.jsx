// Crown & Clown tab — clown / mvp voting for an inhouse match.
//
// Two compact columns side by side (MVP | Clown). Each shows only the players
// who actually received votes (ranked) plus one popover picker to cast your
// vote — no per-row buttons. The winner of each is derived server-side: once
// the per-game quorum is met and the leader clears the winner floor, the
// most-voted player wins (ties broken by voters' inhouse rating) and gets the
// badge here + on the scoreboard. See app/inhouse/awards.py.

import { useMemo } from "react";

import { useCastMatchVote, useCurrentUser, useMatchVotes } from "../../api/queries.js";
import { AwardBadge } from "../../components/match/AwardBadge.jsx";
import { VotePicker } from "../../components/match/VotePicker.jsx";
import { ErrorBox, Loading } from "../../components/Loading.jsx";
import { Avatar } from "../../components/ui/Avatar.jsx";
import { Card } from "../../components/ui/Card.jsx";
import { displayName } from "../../lib/format.js";

const CATEGORIES = [
  { key: "mvp", emoji: "👑", title: "MVP" },
  { key: "clown", emoji: "🤡", title: "Clown" },
];

export function Votes({ match }) {
  const matchId = match.match_id;
  const isInhouse = match.source === "inhouse";
  const me = useCurrentUser();
  const mySteamId = me.data?.steam_id ?? null;
  const votes = useMatchVotes(matchId, isInhouse);
  const castVote = useCastMatchVote(matchId);

  const playerMap = useMemo(() => {
    const m = new Map();
    (match.players ?? []).forEach((p) => m.set(p.steam_id, p));
    return m;
  }, [match.players]);

  // Everyone but the viewer is a candidate (no self-votes).
  const candidates = useMemo(
    () => (match.players ?? []).filter((p) => p.steam_id !== mySteamId),
    [match.players, mySteamId],
  );

  if (!isInhouse) {
    return (
      <Card>
        <div style={notice}>voting is only available for inhouse matches</div>
      </Card>
    );
  }
  if (votes.isLoading) return <Loading label="loading votes…" />;
  if (votes.isError) return <ErrorBox error={votes.error} />;

  const data = votes.data;

  let blockedReason = null;
  if (!data.can_vote) {
    if (!mySteamId) blockedReason = "sign in to vote";
    else if (!me.data?.is_friend) blockedReason = "only friends can vote";
    else blockedReason = "only players who played in this match can vote";
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      {castVote.error && <ErrorBox error={castVote.error} />}
      <Card padded={false}>
        <div style={{ display: "flex", flexWrap: "wrap" }}>
          {CATEGORIES.map((cat, i) => (
            <Column
              key={cat.key}
              cat={cat}
              first={i === 0}
              tallies={data[cat.key] ?? []}
              winnerSteamId={data.awards?.[`${cat.key}_steam_id`] ?? null}
              myVote={data.my_votes?.[`${cat.key}_steam_id`] ?? null}
              minTotal={data.min_total_votes}
              candidates={candidates}
              playerMap={playerMap}
              canVote={data.can_vote}
              pending={castVote.isPending}
              onVote={(target) =>
                castVote.mutate({ category: cat.key, target_steam_id: target })
              }
            />
          ))}
        </div>
      </Card>
      {blockedReason && <div style={hint}>{blockedReason}</div>}
    </div>
  );
}

function Column({
  cat,
  first,
  tallies,
  winnerSteamId,
  myVote,
  minTotal,
  candidates,
  playerMap,
  canVote,
  pending,
  onVote,
}) {
  const total = tallies.reduce((n, t) => n + t.count, 0);
  const needed = Math.max(0, minTotal - total);
  // Quorum reached but no winner ⇒ a tie / nobody cleared the winner floor.
  const undecided = needed === 0 && !winnerSteamId && total > 0;

  return (
    <div
      style={{
        flex: "1 1 260px",
        minWidth: 0,
        padding: "14px 16px",
        borderLeft: first ? "none" : "1px solid var(--border)",
      }}
    >
      <div style={colHeader}>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
          <span style={{ fontSize: 15 }}>{cat.emoji}</span>
          <span style={colTitle}>{cat.title}</span>
        </span>
        {winnerSteamId ? (
          <span style={{ ...statusPill, color: "var(--positive)" }}>decided</span>
        ) : undecided ? (
          <span style={statusPill} title="quorum reached, but no clear leader yet">
            no clear winner
          </span>
        ) : (
          <span style={statusPill} title={`${needed} more vote${needed === 1 ? "" : "s"} to decide`}>
            {total}/{minTotal}
          </span>
        )}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 4, marginBottom: canVote ? 12 : 0 }}>
        {tallies.map((t) => {
          const p = playerMap.get(t.target_steam_id);
          const isWinner = t.target_steam_id === winnerSteamId;
          return (
            <div
              key={t.target_steam_id}
              style={{
                padding: "5px 8px",
                borderRadius: "var(--radius-sm)",
                background: isWinner ? "var(--surface-2)" : "transparent",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                {p && <Avatar player={p} size={22} />}
                <span style={{ flex: 1, minWidth: 0, fontSize: 13, color: "var(--fg-1)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {p ? displayName(p) : t.target_steam_id}
                </span>
                {isWinner && <AwardBadge kind={cat.key} compact />}
                <span style={countStyle}>{t.count}</span>
              </div>
              <Voters steamIds={t.voter_steam_ids} playerMap={playerMap} />
            </div>
          );
        })}
        {tallies.length === 0 && <div style={emptyRow}>no votes yet</div>}
      </div>

      {canVote && (
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span style={voteLabel}>your vote</span>
          <VotePicker
            candidates={candidates}
            value={myVote}
            onPick={onVote}
            disabled={pending}
            placeholder="pick…"
          />
        </div>
      )}
    </div>
  );
}

// Who voted for this player — a small wrapped row of avatars + first names,
// indented under the tally row. Each avatar is tooltipped with the full name.
function Voters({ steamIds, playerMap }) {
  if (!steamIds || steamIds.length === 0) return null;
  return (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        gap: 4,
        marginTop: 4,
        marginLeft: 30, // align under the name, past the 22px avatar + gap
      }}
    >
      {steamIds.map((sid) => {
        const p = playerMap.get(sid);
        const name = displayName(p) || sid;
        return (
          <span
            key={sid}
            title={name}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 4,
              padding: "1px 6px 1px 2px",
              borderRadius: 999,
              background: "var(--surface-2)",
              maxWidth: 120,
            }}
          >
            {p && <Avatar player={p} size={14} />}
            <span
              style={{
                fontSize: 10,
                color: "var(--fg-3)",
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}
            >
              {name}
            </span>
          </span>
        );
      })}
    </div>
  );
}

const notice = {
  padding: 24,
  color: "var(--fg-3)",
  fontFamily: "var(--font-mono)",
  fontSize: 12,
};
const hint = {
  fontFamily: "var(--font-mono)",
  fontSize: 11,
  color: "var(--fg-3)",
};
const colHeader = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  gap: 8,
  marginBottom: 10,
  paddingBottom: 8,
  borderBottom: "1px solid var(--border)",
};
const colTitle = {
  fontFamily: "var(--font-mono)",
  fontSize: 12,
  fontWeight: 600,
  color: "var(--fg-0)",
  textTransform: "uppercase",
  letterSpacing: "0.1em",
};
const statusPill = {
  fontFamily: "var(--font-mono)",
  fontVariantNumeric: "tabular-nums",
  fontSize: 11,
  color: "var(--fg-3)",
};
const countStyle = {
  fontFamily: "var(--font-mono)",
  fontVariantNumeric: "tabular-nums",
  fontSize: 13,
  fontWeight: 600,
  color: "var(--fg-1)",
};
const emptyRow = {
  padding: "6px 8px",
  fontFamily: "var(--font-mono)",
  fontSize: 11,
  color: "var(--fg-3)",
};
const voteLabel = {
  fontFamily: "var(--font-mono)",
  fontSize: 10,
  color: "var(--fg-3)",
  textTransform: "uppercase",
  letterSpacing: "0.08em",
};
