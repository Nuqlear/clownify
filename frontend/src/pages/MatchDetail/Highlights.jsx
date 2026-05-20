// Highlights tab — table of every detected highlight for this match. Each row
// has an "Open in CS2" deep link whose href is the server-built `steam://` URI;
// the browser hands the URI off to Steam and we never see the click.
//
// Layout matches the design kit's HighlightsTab: bolt icon + lowercase label
// + significance bar + open button.

import { Card } from "../../components/ui/Card.jsx";
import { Avatar } from "../../components/ui/Avatar.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { Icon } from "../../components/ui/Icon.jsx";
import { prettyHighlightType } from "../../components/MatchCard.jsx";
import { Empty } from "../../components/Loading.jsx";
import { aliasTag, displayName } from "../../lib/format.js";

export function Highlights({ match }) {
  if (!match.highlights || match.highlights.length === 0) {
    return <Empty>no highlights detected for this match yet.</Empty>;
  }

  const players = Object.fromEntries(match.players.map((p) => [p.steam_id, p]));
  const ranked = [...match.highlights].sort(
    (a, b) => (b.significance_score ?? 0) - (a.significance_score ?? 0),
  );

  return (
    <Card padded={false}>
      <div
        style={{
          padding: "14px 18px",
          borderBottom: "1px solid var(--border)",
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {ranked.length} highlight candidate{ranked.length === 1 ? "" : "s"} · ranked by significance
      </div>

      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr>
            {["#", "type", "player", "round", "significance", ""].map((h, i) => (
              <th
                key={i}
                style={{
                  textAlign: i <= 2 ? "left" : "right",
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
          {ranked.map((h, i) => {
            const p = players[h.player_steam_id];
            const last = i === ranked.length - 1;
            const bottom = last ? "none" : "1px solid var(--border)";
            return (
              <tr key={h.id}>
                <td style={cell(bottom, "var(--fg-3)")}>{i + 1}</td>
                <td style={{ ...cell(bottom), padding: "10px 14px" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <Icon name="bolt" size={12} style={{ color: "var(--accent)" }} />
                    <span style={{ fontSize: 13, color: "var(--fg-1)", fontFamily: "var(--font-sans)" }}>
                      {prettyHighlightType(h.type)}
                    </span>
                  </div>
                </td>
                <td style={{ ...cell(bottom), padding: "10px 14px" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    {p && <Avatar player={p} size={22} />}
                    <span style={{ fontSize: 13, color: "var(--fg-1)", fontFamily: "var(--font-sans)" }}>
                      {p ? displayName(p) : "unknown"}
                    </span>
                  </div>
                </td>
                <td style={{ ...cell(bottom, "var(--fg-2)"), textAlign: "right" }}>
                  round {h.round_number}
                </td>
                <td style={{ ...cell(bottom), textAlign: "right" }}>
                  <SignificanceBar score={h.significance_score ?? 0} />
                </td>
                <td style={{ ...cell(bottom), textAlign: "right" }}>
                  {h.steam_deep_link ? (
                    <Button variant="ghost" size="sm" as="a" href={h.steam_deep_link}>
                      <Icon name="ext" size={11} />
                      open
                    </Button>
                  ) : (
                    <span
                      style={{
                        fontFamily: "var(--font-mono)",
                        fontSize: 11,
                        color: "var(--fg-muted)",
                      }}
                    >
                      no demo
                    </span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Card>
  );
}

function cell(bottomBorder, color = "var(--fg-1)") {
  return {
    padding: "10px 14px",
    borderBottom: bottomBorder,
    fontFamily: "var(--font-mono)",
    fontVariantNumeric: "tabular-nums",
    fontSize: 13,
    color,
  };
}

function SignificanceBar({ score }) {
  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
      <div
        style={{
          width: 80,
          height: 4,
          background: "var(--surface-3)",
          borderRadius: 999,
          overflow: "hidden",
        }}
      >
        <div style={{ height: "100%", width: `${Math.min(100, score)}%`, background: "var(--accent)" }} />
      </div>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          fontVariantNumeric: "tabular-nums",
          color: "var(--fg-2)",
          minWidth: 26,
          textAlign: "right",
        }}
      >
        {score}
      </span>
    </div>
  );
}
