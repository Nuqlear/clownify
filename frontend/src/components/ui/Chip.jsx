const TONES = {
  win:     { background: "var(--positive-bg)", color: "var(--positive)" },
  loss:    { background: "var(--negative-bg)", color: "var(--negative)" },
  draw:    { background: "var(--warning-bg)",  color: "var(--warning)" },
  info:    { background: "var(--info-bg)",     color: "var(--info)" },
  accent:  { background: "color-mix(in oklab, var(--accent) 18%, transparent)", color: "var(--accent)" },
  outline: { background: "transparent", color: "var(--fg-2)", border: "1px solid var(--border)" },
  neutral: { background: "var(--surface-2)",   color: "var(--fg-2)" },
};

export function Chip({ tone = "neutral", children, style }) {
  return (
    <span style={{
      display: "inline-flex",
      alignItems: "center",
      gap: 6,
      padding: "2px 8px",
      borderRadius: "var(--radius-xs)",
      fontFamily: "var(--font-mono)",
      fontSize: 11,
      letterSpacing: "0.02em",
      lineHeight: 1.4,
      ...TONES[tone],
      ...style,
    }}>
      {children}
    </span>
  );
}
