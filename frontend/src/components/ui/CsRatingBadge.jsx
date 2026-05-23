// Rating badge — Premier rank tile + inhouse mirror.
//
// Asset: /icons/ranks/premier_rating_bg_large.svg from itzarty/csgo-rank-icons
// (gray-only). We tint it via the same mask-image trick used for weapon /
// tag icons: the SVG is the silhouette and `background-color` paints it.
// The rating number is a separate white overlay on top.
//
// `CsRatingBadge` paints with Premier tier colors (silver → blue → purple
// → pink → red → gold), so a player's badge color tracks their CS Rating
// band.
//
// `InhouseRatingBadge` uses the same silhouette flipped horizontally and
// a constant brand-orange fill — visually distinct from any Premier tier
// at a glance, while still reading as "the same family of thing".

const SIZES = {
  sm: { height: 22, fontSize: 12 },
  lg: { height: 52, fontSize: 26 },
};

const ASPECT = 178 / 64;
const ASSET_URL = "/icons/ranks/premier_rating_bg_large.svg";

// CS2 Premier rating bands — Valve's progression (gray → blue → purple →
// pink → red → gold) pulled into clownify's muted dark palette via
// color-mix: each tier hue is blended ~65% with --ink-700, so neighbouring
// tiers stay distinguishable but the whole set sits with the rest of the
// UI instead of glowing like the in-game neon tile.
function tierColor(rating) {
  // Raw tier hues, evenly spaced around the CS2 progression. Each is then
  // mixed with the dark surface for the final paint.
  let base;
  if (rating < 5000) base = "#a8b0bc";       // silver
  else if (rating < 10000) base = "#5AA9FF"; // light blue (--blue-500)
  else if (rating < 15000) base = "#3b6dc7"; // mid blue
  else if (rating < 20000) base = "#8b5fd4"; // purple
  else if (rating < 25000) base = "#d65fae"; // pink
  else if (rating < 30000) base = "#F25555"; // red (--red-500)
  else base = "#F2C94C";                       // gold (--yellow-500)
  return `color-mix(in oklab, ${base} 65%, var(--ink-700))`;
}

const INHOUSE_COLOR = "color-mix(in oklab, var(--accent) 70%, var(--ink-700))";
// Empty-state fill — muted slate so the badge shape stays consistent
// across ladders when a player has no rating yet, without implying a
// real score. Shared between Premier and Inhouse so both empty states
// look identical.
const EMPTY_COLOR = "color-mix(in oklab, var(--fg-3) 35%, var(--ink-700))";

// Shared internals so the inhouse variant tracks any silhouette tweaks
// (asset swap, parallelogram nudge math, font sizing) automatically.
function BadgeShell({ value, color, size, title, flip = false, label = null }) {
  const { height, fontSize } = SIZES[size];
  const width = Math.round(height * ASPECT);
  // Labels only fit legibly on the lg badge. The sm variant lives inside
  // tables and tooltips where surrounding context already identifies the
  // ladder; cramming "premier"/"inhouse" into a 22px-tall pill would just
  // be noise.
  const showLabel = label && size === "lg";
  return (
    <div
      title={title}
      style={{
        position: "relative",
        display: "inline-block",
        width,
        height,
        verticalAlign: "middle",
      }}
    >
      <span
        aria-hidden
        style={{
          position: "absolute",
          inset: 0,
          backgroundColor: color,
          WebkitMaskImage: `url(${ASSET_URL})`,
          maskImage: `url(${ASSET_URL})`,
          WebkitMaskRepeat: "no-repeat",
          maskRepeat: "no-repeat",
          WebkitMaskSize: "100% 100%",
          maskSize: "100% 100%",
          transform: flip ? "scaleX(-1)" : undefined,
        }}
      />
      <span
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize,
          fontWeight: 700,
          color: "#ffffff",
          letterSpacing: "0.02em",
          lineHeight: 1,
          textShadow: "0 1px 1px rgba(0,0,0,0.35)",
        }}
      >
        {value}
      </span>
      {showLabel && (
        <span
          aria-hidden
          style={{
            position: "absolute",
            // Bottom-center keeps the label offset uniform across variants
            // — both cant directions widen the shape near the centre of
            // the bottom edge, so we don't need cant-aware insets.
            bottom: 3,
            left: "50%",
            transform: "translateX(-50%)",
            fontFamily: "var(--font-mono)",
            fontSize: 8,
            fontWeight: 600,
            color: "rgba(255, 255, 255, 0.75)",
            letterSpacing: "0.08em",
            lineHeight: 1,
            pointerEvents: "none",
          }}
        >
          {label}
        </span>
      )}
    </div>
  );
}

export function CsRatingBadge({ rating, size = "sm", title = "Premier Rating" }) {
  const empty = rating == null;
  return (
    <BadgeShell
      value={empty ? "—" : rating.toLocaleString()}
      color={empty ? EMPTY_COLOR : tierColor(rating)}
      size={size}
      title={empty ? `${title} — no matches yet` : title}
      label="premier"
    />
  );
}

export function InhouseRatingBadge({
  rating,
  size = "sm",
  title = "Inhouse rating (current season)",
}) {
  const empty = rating == null;
  return (
    <BadgeShell
      value={empty ? "—" : rating.toLocaleString()}
      color={empty ? EMPTY_COLOR : INHOUSE_COLOR}
      size={size}
      title={empty ? `${title} — no matches yet` : title}
      flip
      label="inhouse"
    />
  );
}

// Signed inhouse rating delta — green/red based on direction. ``—`` for
// missing deltas (pending/live lobbies, or matches whose rating_service
// step hasn't written history yet).
export function RatingDelta({ delta, title }) {
  if (delta == null) {
    return (
      <span style={{ color: "var(--fg-3)" }} title={title}>
        —
      </span>
    );
  }
  const color =
    delta > 0 ? "var(--positive)" : delta < 0 ? "var(--negative)" : "var(--fg-2)";
  const sign = delta > 0 ? "+" : "";
  return (
    <span style={{ color }} title={title}>
      {sign}
      {delta}
    </span>
  );
}
