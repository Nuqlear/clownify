// FeedCard — one match in the feed.
//
// Layout (mockup `ui_kits/web/Feed.jsx`):
//   [map tile] [result chip] [meta] [chevron]   ← clickable header
//   per-friend row × N                           ← K/D · ADR · ★rating · inline highlight
//   highlight footer (tinted)                    ← top 2 + "+N more"
//
// Real API gives us `card.friends[i].{steam_id, kills, deaths, assists, adr,
// rating_hltv, kast_percent, side_start, alias, display_name, avatar_url,
// top_highlight_type}` + `card.highlights[]` + `card.highlight_count` +
// `card.final_score_t/ct + card.played_at + card.map + card.match_id`.

import { Link } from "react-router-dom";
import { Card } from "./ui/Card.jsx";
import { Chip } from "./ui/Chip.jsx";
import { Avatar } from "./ui/Avatar.jsx";
import { Icon } from "./ui/Icon.jsx";
import { aliasTag, displayName, fmtNumber, fmtRelativeTime } from "../lib/format.js";
import { mapMeta } from "../lib/maps.js";
import { MapIcon } from "./ui/MapIcon.jsx";

const TYPE_PRETTY = {
  ace: "ace",
  multi_5k: "5k",
  multi_4k: "quadkill",
  multi_3k: "triple",
  multi_2k: "double",
  clutch_1v1_won: "1v1 clutch",
  clutch_1v2_won: "1v2 clutch",
  clutch_1v3_won: "1v3 clutch",
  clutch_1v4_won: "1v4 clutch",
  clutch_1v5_won: "1v5 clutch",
  knife_kill: "knife kill",
  grenade_kill: "grenade kill",
  wallbang_multi: "wallbang multi",
  smoke_kill: "smoke kill",
  awp_multi: "awp multi",
  ninja_defuse: "ninja defuse",
  pistol_round_mvp: "pistol mvp",
  util_heavy_round: "util-heavy",
  opening_kill: "opener",
};

export function prettyHighlightType(t) {
  return TYPE_PRETTY[t] ?? t.toLowerCase().replace(/_/g, " ");
}

function deriveOutcome(card) {
  const headline = card.friends?.[0];
  if (!headline) return null;
  // Prefer team-identity scores (the in-game scoreboard "13-3" numbers).
  // Fall back to side scores for older matches that haven't been re-parsed
  // since team_score persistence landed.
  const tScore = card.team_score_t ?? card.final_score_t;
  const ctScore = card.team_score_ct ?? card.final_score_ct;
  if (tScore == null || ctScore == null) return null;
  const mine = headline.side_start === "T" ? tScore : ctScore;
  const opp = headline.side_start === "T" ? ctScore : tScore;
  if (mine > opp) return { tone: "win", label: "win", mine, opp };
  if (mine < opp) return { tone: "loss", label: "loss", mine, opp };
  return { tone: "draw", label: "draw", mine, opp };
}

export function MatchCard({ card }) {
  const outcome = deriveOutcome(card);
  // Top performer by rating — earns the "top" inline label.
  const topPerformer = (card.friends ?? []).reduce(
    (best, f) => (best == null || (f.rating_hltv ?? 0) > (best.rating_hltv ?? 0) ? f : best),
    null,
  );

  // Highlight teasers: prefer top 2 by significance (already sorted by API).
  const teasers = (card.highlights ?? []).slice(0, 2);
  const remaining = Math.max(0, (card.highlight_count ?? card.highlights?.length ?? 0) - teasers.length);

  return (
    <Card padded={false}>
      <Header card={card} outcome={outcome} />
      <div style={{ padding: "8px 0" }}>
        {card.friends.map((f) => (
          <FriendRow
            key={f.steam_id}
            friend={f}
            matchId={card.match_id}
            isTop={topPerformer?.steam_id === f.steam_id}
            inlineHighlight={f.top_highlight_type}
          />
        ))}
      </div>
      {teasers.length > 0 && <HighlightFooter teasers={teasers} remaining={remaining} />}
    </Card>
  );
}

function Header({ card, outcome }) {
  return (
    <Link
      to={`/match/${card.match_id}`}
      style={{
        display: "grid",
        gridTemplateColumns: "auto auto 1fr auto",
        alignItems: "center",
        gap: 14,
        padding: "12px 18px",
        borderBottom: "1px solid var(--border)",
        textDecoration: "none",
        borderRadius: 0,
        color: "inherit",
      }}
      onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
    >
      <MapTile map={card.map} />
      {outcome ? (
        <Chip tone={outcome.tone}>
          {outcome.label} {outcome.mine}–{outcome.opp}
        </Chip>
      ) : (
        <Chip tone="neutral">unparsed</Chip>
      )}
      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
        premier · {fmtRelativeTime(card.played_at)}
      </span>
      <Icon name="chevronR" size={14} style={{ color: "var(--fg-3)" }} />
    </Link>
  );
}

function MapTile({ map }) {
  const meta = mapMeta(map);
  return (
    <div
      title={meta.label}
      style={{
        width: 56,
        height: 32,
        borderRadius: "var(--radius-sm)",
        background: "var(--surface-2)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <MapIcon map={map} size={28} title={meta.label} />
    </div>
  );
}

function FriendRow({ friend, matchId, isTop, inlineHighlight }) {
  const rating = friend.rating_hltv;
  const ratingColor =
    rating == null
      ? "var(--fg-3)"
      : rating >= 1.2
        ? "var(--positive)"
        : rating < 0.85
          ? "var(--negative)"
          : "var(--fg-1)";

  return (
    <Link
      to={`/players/${friend.steam_id}`}
      style={{
        display: "grid",
        gridTemplateColumns: "180px 90px 80px 80px 1fr",
        alignItems: "center",
        gap: 14,
        padding: "6px 18px",
        textDecoration: "none",
        color: "inherit",
        borderBottom: "none",
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
      onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
      onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
        <Avatar player={friend} size={24} />
        <span
          style={{
            fontSize: 13,
            color: "var(--fg-1)",
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {displayName(friend)}
        </span>
        {isTop && (
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 10,
              color: "var(--accent)",
              textTransform: "uppercase",
              letterSpacing: "0.06em",
            }}
          >
            top
          </span>
        )}
      </div>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 13,
          color: "var(--fg-1)",
        }}
      >
        {friend.kills ?? "—"}
        <span style={{ color: "var(--fg-3)" }}>/</span>
        {friend.deaths ?? "—"}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 13,
          color: "var(--fg-2)",
        }}
      >
        <span style={{ color: "var(--fg-3)", fontSize: 10, marginRight: 4 }}>ADR</span>
        {fmtNumber(friend.adr, 0)}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 13,
          color: ratingColor,
        }}
      >
        <span style={{ color: "var(--fg-3)", fontSize: 10, marginRight: 4 }}>★</span>
        {fmtNumber(rating, 2)}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--accent)",
          textAlign: "right",
        }}
      >
        {inlineHighlight ? prettyHighlightType(inlineHighlight) : ""}
      </span>
    </Link>
  );
}

function HighlightFooter({ teasers, remaining }) {
  return (
    <div
      style={{
        padding: "10px 18px 14px",
        borderTop: "1px solid var(--border)",
        background: "color-mix(in oklab, var(--accent) 4%, transparent)",
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {teasers.map((h) => (
          <div
            key={h.id ?? `${h.type}-${h.round_number}`}
            style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 13 }}
          >
            <Icon name="bolt" size={13} style={{ color: "var(--accent)" }} />
            <span style={{ color: "var(--fg-1)" }}>{prettyHighlightType(h.type)}</span>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-2)" }}>
              {h.player_display_name || h.player_alias || ""}
              {h.round_number != null ? ` · round ${h.round_number}` : ""}
            </span>
          </div>
        ))}
        {remaining > 0 && (
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              paddingLeft: 23,
            }}
          >
            +{remaining} more highlight{remaining > 1 ? "s" : ""}
          </div>
        )}
      </div>
    </div>
  );
}
