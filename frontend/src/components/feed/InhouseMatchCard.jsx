// Inhouse match feed card — team-vs-team layout with both rosters at
// equal weight (design D14).
//
// Unlike the Premier card we do NOT pick a "your team" perspective —
// both teams are first-class. Team labels are synthesized at render
// time ("Team A" / "Team B"); the backend doesn't store names.

import { Link } from "react-router-dom";
import { Card } from "../ui/Card.jsx";
import { Chip } from "../ui/Chip.jsx";
import { Avatar } from "../ui/Avatar.jsx";
import { Icon } from "../ui/Icon.jsx";
import { MapIcon } from "../ui/MapIcon.jsx";
import {
  highlightMeta,
  polarityTone,
  prettyHighlightType,
} from "../MatchCard.jsx";
import { useHighlightTypeLookup } from "../../api/queries.js";
import { displayName, fmtNumber, fmtRelativeTime } from "../../lib/format.js";
import { mapMeta } from "../../lib/maps.js";

const STATUS_LABEL = {
  live: "in progress",
  complete: "final",
  cancelled: "cancelled",
};

function scoreLabel(status, a, b) {
  if (status === "complete" && a != null && b != null) return `${a}–${b}`;
  if (status === "cancelled") return "cancelled";
  if (status === "live") return "in progress";
  return "awaiting parse";
}

function chipTone(status, teamAScore, teamBScore) {
  if (status === "live") return "neutral";
  if (status === "cancelled") return "loss";
  // For complete matches, both teams are first-class — no friend
  // perspective. Use a neutral chip with the literal score so neither
  // side is rendered as the winning team's "tone".
  return teamAScore != null && teamBScore != null ? "neutral" : "neutral";
}

export function InhouseMatchCard({ item }) {
  const p = item.payload;
  const types = useHighlightTypeLookup();
  const teasers = (p.highlights ?? []).slice(0, 2);
  const remaining = Math.max(0, (p.highlight_count ?? p.highlights?.length ?? 0) - teasers.length);

  // Route gating: link to the lobby for live/cancelled (so selected
  // players can grab connect-string); link to the match detail page
  // for complete matches.
  const headerHref =
    p.match_id ? `/match/${p.match_id}` : `/inhouse/lobbies/${p.lobby_id}`;

  return (
    <Card padded={false}>
      <Link
        to={headerHref}
        style={{
          display: "grid",
          gridTemplateColumns: "auto auto 1fr auto",
          alignItems: "center",
          gap: 14,
          padding: "12px 18px",
          borderBottom: "1px solid var(--border)",
          textDecoration: "none",
          color: "inherit",
        }}
        onMouseEnter={(e) => (e.currentTarget.style.background = "var(--surface-2)")}
        onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
      >
        <MapTile map={p.map} />
        <Chip tone={chipTone(p.status, p.team_a_score, p.team_b_score)}>
          {scoreLabel(p.status, p.team_a_score, p.team_b_score)}
        </Chip>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
          inhouse · season {p.season_id} ·{" "}
          {fmtRelativeTime(p.played_at)}
          {p.status !== "complete" && (
            <>
              {" "}· <span style={{ color: "var(--accent)" }}>{STATUS_LABEL[p.status] || p.status}</span>
            </>
          )}
        </span>
        <Icon name="chevronR" size={14} style={{ color: "var(--fg-3)" }} />
      </Link>

      <div
        style={{
          padding: "10px 0",
          display: "grid",
          gridTemplateColumns: "1fr auto 1fr",
          alignItems: "stretch",
          gap: 0,
        }}
      >
        <TeamColumn label="Team A" players={p.team_a} score={p.team_a_score} />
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
        <TeamColumn label="Team B" players={p.team_b} score={p.team_b_score} align="right" />
      </div>

      {teasers.length > 0 && (
        <HighlightFooter teasers={teasers} remaining={remaining} types={types} />
      )}
    </Card>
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

function TeamColumn({ label, players, score, align }) {
  return (
    <div
      style={{
        padding: "0 18px",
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
            textTransform: "lowercase",
          }}
        >
          {label}
        </span>
        {score != null && (
          <span
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 16,
              fontVariantNumeric: "tabular-nums",
              color: "var(--fg-1)",
            }}
          >
            {score}
          </span>
        )}
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
        {players.map((pl) => (
          <PlayerRow key={pl.steam_id} player={pl} align={align} />
        ))}
      </div>
    </div>
  );
}

function PlayerRow({ player, align }) {
  const rating = player.rating_hltv;
  const ratingColor =
    rating == null
      ? "var(--fg-3)"
      : rating >= 1.2
        ? "var(--positive)"
        : rating < 0.85
          ? "var(--negative)"
          : "var(--fg-2)";
  const isRight = align === "right";
  return (
    <Link
      to={`/players/${player.steam_id}`}
      style={{
        display: "grid",
        gridTemplateColumns: isRight ? "1fr auto auto auto" : "auto auto auto 1fr",
        alignItems: "center",
        gap: 10,
        padding: "4px 0",
        textDecoration: "none",
        color: "inherit",
        direction: isRight ? "rtl" : "ltr",
      }}
    >
      <span
        style={{
          display: "flex",
          alignItems: "center",
          gap: 8,
          minWidth: 0,
          direction: "ltr",
          justifyContent: isRight ? "flex-end" : "flex-start",
        }}
      >
        <Avatar player={player} size={20} />
        <span
          style={{
            fontSize: 12,
            color: "var(--fg-1)",
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {displayName(player)}
        </span>
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          fontVariantNumeric: "tabular-nums",
          color: "var(--fg-2)",
          direction: "ltr",
        }}
        title="kills / deaths"
      >
        {player.kills ?? "—"}
        <span style={{ color: "var(--fg-3)" }}>/</span>
        {player.deaths ?? "—"}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          fontVariantNumeric: "tabular-nums",
          color: "var(--fg-2)",
          direction: "ltr",
        }}
        title="average damage per round"
      >
        {fmtNumber(player.adr, 0)}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          fontVariantNumeric: "tabular-nums",
          color: ratingColor,
          direction: "ltr",
        }}
        title={
          player.top_highlight_type
            ? `top highlight: ${prettyHighlightType(player.top_highlight_type)}`
            : "HLTV rating"
        }
      >
        ★ {fmtNumber(rating, 2)}
      </span>
    </Link>
  );
}

function HighlightFooter({ teasers, remaining, types }) {
  const hasLowlight = teasers.some((h) => h.polarity === "lowlight");
  const bgVar = hasLowlight ? "var(--danger, #d4574e)" : "var(--accent)";
  return (
    <div
      style={{
        padding: "10px 18px 14px",
        borderTop: "1px solid var(--border)",
        background: `color-mix(in oklab, ${bgVar} 4%, transparent)`,
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {teasers.map((h) => {
          const tone = polarityTone(h.polarity);
          const meta = highlightMeta(types, h.type);
          return (
            <div
              key={h.id ?? `${h.type}-${h.round_number}`}
              style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 13 }}
              title={meta.description || undefined}
            >
              <Icon name={tone.icon} size={13} style={{ color: tone.color }} />
              <span style={{ color: "var(--fg-1)" }}>{meta.label}</span>
              <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-2)" }}>
                round {h.round_number}
              </span>
            </div>
          );
        })}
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
