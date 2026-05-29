// Upgrader ring (CS gambling-site style): the win chance is drawn as an arc
// from the top, and a pointer spins and decelerates to land at `angle`. The
// caller drives `angle` from the server's roll (roll × 360°), so the pointer
// lands inside the win arc exactly when the upgrade succeeded — the visual is
// the real outcome, not a fake.
//
// `outcome` ("win" | "loss" | null) is the settled result. Until then the arc
// is the neutral accent (odds, not outcome); on settle the arc + pointer snap
// to green (win) / red (loss) so the end state can't be misread as a success
// just because the orange odds arc happened to fill most of the ring. Arc caps
// are butt (not round): a round cap bulges ~half a stroke past the true
// probability boundary, which made a near-top loss look like it landed inside
// the win zone.

export function UpgradeRing({ probability, angle, spinning, outcome, onSettle, size = 248, children }) {
  const stroke = 14;
  const r = size / 2 - stroke / 2 - 2;
  const c = 2 * Math.PI * r;
  const p = Math.max(0, Math.min(1, probability || 0));

  const settled = !spinning && (outcome === "win" || outcome === "loss");
  const outcomeColor = outcome === "win" ? "var(--positive)" : "var(--negative)";
  const arcColor = settled ? outcomeColor : "var(--accent)";
  const pointerColor = settled ? outcomeColor : "var(--fg-0)";

  return (
    <div style={{ position: "relative", width: size, height: size, margin: "0 auto" }}>
      <svg width={size} height={size} style={{ transform: "rotate(-90deg)" }}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--surface-2)" strokeWidth={stroke} />
        {p > 0 && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke={arcColor}
            strokeWidth={stroke}
            strokeDasharray={`${p * c} ${c}`}
            strokeLinecap="butt"
            style={{ transition: "stroke 0.25s ease" }}
          />
        )}
      </svg>

      {/* spinning pointer */}
      <div
        onTransitionEnd={spinning ? onSettle : undefined}
        style={{
          position: "absolute",
          inset: 0,
          transform: `rotate(${angle}deg)`,
          transition: spinning ? "transform 4.8s cubic-bezier(0.1, 0.78, 0.16, 1)" : "none",
        }}
      >
        <div
          style={{
            position: "absolute",
            top: -4,
            left: "50%",
            transform: "translateX(-50%)",
            width: 0,
            height: 0,
            borderLeft: "10px solid transparent",
            borderRight: "10px solid transparent",
            borderTop: `18px solid ${pointerColor}`,
            filter: "drop-shadow(0 2px 3px rgba(0,0,0,0.55))",
            transition: "border-top-color 0.25s ease",
          }}
        />
      </div>

      {/* centre content (prize art + chance) */}
      <div
        style={{
          position: "absolute",
          inset: stroke + 12,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 6,
          textAlign: "center",
        }}
      >
        {children}
      </div>
    </div>
  );
}
