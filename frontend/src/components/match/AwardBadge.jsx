// Clown / MVP award badge. Rendered next to a player's nickname on the
// inhouse scoreboard (compact, emoji-only) and in the Votes tab (with label).
// The winner is derived server-side from participant votes — see
// app/inhouse/awards.py — so this component only renders what it's told.

const AWARDS = {
  mvp: {
    emoji: "👑",
    label: "MVP",
    title: "Match MVP — most participant votes",
    color: "var(--warning)",
    bg: "var(--warning-bg)",
  },
  clown: {
    emoji: "🤡",
    label: "CLOWN",
    title: "Match clown — most participant votes",
    color: "var(--fg-2)",
    bg: "var(--surface-2)",
  },
};

export function AwardBadge({ kind, compact = false }) {
  const a = AWARDS[kind];
  if (!a) return null;
  if (compact) {
    // Emoji-only chip for tight rows (scoreboard nickname cell).
    return (
      <span
        title={a.title}
        aria-label={a.label}
        style={{ fontSize: 14, lineHeight: 1, cursor: "default" }}
      >
        {a.emoji}
      </span>
    );
  }
  return (
    <span
      title={a.title}
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 5,
        padding: "2px 8px",
        borderRadius: "var(--radius-xs)",
        background: a.bg,
        color: a.color,
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        fontWeight: 600,
        letterSpacing: "0.04em",
        lineHeight: 1.4,
      }}
    >
      <span style={{ fontSize: 13 }}>{a.emoji}</span>
      {a.label}
    </span>
  );
}
