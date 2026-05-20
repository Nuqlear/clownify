import { Card } from "./Card.jsx";
import { Sparkline } from "./Sparkline.jsx";

const TONE_COLOR = {
  pos: "var(--positive)",
  neg: "var(--negative)",
  neutral: "var(--fg-3)",
};

export function Kpi({ label, value, delta, tone = "neutral", spark, sub }) {
  const color = TONE_COLOR[tone];
  const arrow = tone === "pos" ? "↑" : tone === "neg" ? "↓" : "";
  return (
    <Card style={{ display: "flex", flexDirection: "column", gap: 6, padding: "16px 18px" }}>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {label}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 36,
          lineHeight: 1,
          letterSpacing: "-0.01em",
          fontVariantNumeric: "tabular-nums",
          color: "var(--fg-0)",
          fontWeight: 500,
        }}
      >
        {value}
      </span>
      {delta != null && (
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color }}>
          {arrow} {delta}
        </span>
      )}
      {sub && !delta && (
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>{sub}</span>
      )}
      {spark && <Sparkline data={spark} color={color} width={200} height={22} />}
    </Card>
  );
}
