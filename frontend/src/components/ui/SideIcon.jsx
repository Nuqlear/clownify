// T / CT side badge. Uses Valve's actual scoreboard logos — they ship with
// their own palette so we render as plain <img> rather than via currentColor.

const SLUGS = {
  T: "t_logo",
  t: "t_logo",
  CT: "ct_logo",
  ct: "ct_logo",
};

export function SideIcon({ side, size = 16, style, title }) {
  const slug = SLUGS[side];
  if (!slug) return null;
  const label = title ?? (side === "T" || side === "t" ? "T" : "CT");
  return (
    <img
      src={`/icons/tags/${slug}.svg`}
      alt={label}
      title={label}
      width={size}
      height={size}
      draggable={false}
      style={{ flexShrink: 0, display: "inline-block", verticalAlign: "middle", ...style }}
      onError={(e) => { e.currentTarget.style.visibility = "hidden"; }}
    />
  );
}
