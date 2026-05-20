// Players page — one-row-per-friend cards. Full row is clickable; opens
// /players/:steam_id. Mirrors the design kit's PlayersGrid layout.

import { Link } from "react-router-dom";
import { usePlayers } from "../api/queries.js";
import { Card } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { Icon } from "../components/ui/Icon.jsx";
import { ErrorBox, Loading } from "../components/Loading.jsx";
import { aliasTag, displayName, fmtNumber, fmtRelativeTime } from "../lib/format.js";

export function Players() {
  const q = usePlayers();
  if (q.isLoading) return <Loading label="loading players…" />;
  if (q.isError) return <ErrorBox error={q.error} />;

  const friends = q.data.filter((p) => p.is_friend !== false);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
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
          players
        </h1>
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-3)",
            marginTop: 4,
          }}
        >
          the regulars · {friends.length} friend{friends.length === 1 ? "" : "s"}
        </div>
      </div>

      {friends.length === 0 ? (
        <div
          style={{
            padding: 60,
            textAlign: "center",
            color: "var(--fg-3)",
            fontSize: 13,
            border: "1px dashed var(--border)",
            borderRadius: "var(--radius-lg)",
          }}
        >
          no registered friends yet. ask the admin to add some.
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {friends.map((p) => (
            <PlayerCard key={p.steam_id} player={p} />
          ))}
        </div>
      )}
    </div>
  );
}

function PlayerCard({ player: p }) {
  const winPct =
    p.win_percent != null ? Math.round(p.win_percent) : null;

  return (
    <Link
      to={`/players/${p.steam_id}`}
      style={{
        textDecoration: "none",
        borderBottom: "none",
        color: "inherit",
      }}
    >
      <Card
        padded={false}
        style={{
          cursor: "pointer",
          transition: "all var(--dur-fast) var(--ease-out)",
        }}
        onMouseEnter={(e) => {
          e.currentTarget.style.background = "var(--surface-2)";
          e.currentTarget.style.borderColor = "var(--border-strong)";
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.background = "var(--surface-1)";
          e.currentTarget.style.borderColor = "var(--border)";
        }}
      >
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "auto 1fr auto auto auto",
            gap: 20,
            alignItems: "center",
            padding: 18,
          }}
        >
          <Identity player={p} />
          <StatStrip player={p} />
          <WinLoss matches={p.matches_played} winPct={winPct} />
          <span style={{ display: "flex", alignItems: "center", color: "var(--fg-3)" }}>
            <Icon name="chevronR" size={16} />
          </span>
        </div>
      </Card>
    </Link>
  );
}

function Identity({ player: p }) {
  const name = displayName(p);
  const alias = aliasTag(p);
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 14, minWidth: 0 }}>
      <Avatar player={p} size={56} />
      <div style={{ minWidth: 0 }}>
        <div
          style={{
            fontSize: 22,
            fontWeight: 600,
            color: "var(--fg-0)",
            letterSpacing: "-0.01em",
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {name}
        </div>
        {alias && (
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              marginTop: 2,
            }}
          >
            aka {alias}
          </div>
        )}
        <div
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-3)",
            marginTop: 4,
            whiteSpace: "nowrap",
          }}
        >
          {p.matches_played != null
            ? `${p.matches_played} match${p.matches_played === 1 ? "" : "es"}`
            : "no matches yet"}
          {p.last_match_played_at && (
            <> · last match {fmtRelativeTime(p.last_match_played_at)}</>
          )}
        </div>
      </div>
    </div>
  );
}

function StatStrip({ player: p }) {
  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "repeat(4, minmax(76px, 1fr))",
        gap: 6,
        minWidth: 360,
      }}
    >
      <MiniStat
        label="rating"
        value={fmtNumber(p.rating_hltv, 2)}
        tone={
          p.rating_hltv == null
            ? "neutral"
            : p.rating_hltv >= 1.2
              ? "pos"
              : p.rating_hltv < 0.9
                ? "neg"
                : "neutral"
        }
      />
      <MiniStat label="adr" value={fmtNumber(p.adr, 0)} />
      <MiniStat label="kast" value={p.kast_percent != null ? `${Math.round(p.kast_percent)}%` : "—"} />
      <MiniStat label="hs%" value={p.headshot_percent != null ? `${Math.round(p.headshot_percent)}%` : "—"} />
    </div>
  );
}

function MiniStat({ label, value, tone = "neutral" }) {
  const color =
    tone === "pos" ? "var(--positive)" : tone === "neg" ? "var(--negative)" : "var(--fg-0)";
  return (
    <div
      style={{
        background: "var(--surface-2)",
        padding: "8px 10px",
        borderRadius: "var(--radius-sm)",
      }}
    >
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.06em",
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 16,
          fontVariantNumeric: "tabular-nums",
          color,
          marginTop: 2,
        }}
      >
        {value}
      </div>
    </div>
  );
}

function WinLoss({ matches, winPct }) {
  if (matches == null) {
    return (
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
          minWidth: 120,
          textAlign: "right",
        }}
      >
        no record yet
      </span>
    );
  }
  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "flex-end",
        gap: 4,
        minWidth: 120,
      }}
    >
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 13,
          color: "var(--fg-1)",
        }}
      >
        {matches} match{matches === 1 ? "" : "es"}
      </span>
      {winPct != null && (
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
            whiteSpace: "nowrap",
          }}
        >
          {winPct}% win rate
        </span>
      )}
    </div>
  );
}
