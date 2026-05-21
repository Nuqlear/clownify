// CS Rating badge — Premier rank tile.
//
// Asset: /icons/ranks/premier_rating_bg_large.svg from itzarty/csgo-rank-icons
// (gray-only). We tint it per CS2 Premier rating band via the same
// mask-image trick used for weapon / tag icons: the SVG is the silhouette
// and `background-color` paints it. The rating number is a separate white
// overlay on top.

const SIZES = {
  sm: { height: 22, fontSize: 12 },
  lg: { height: 52, fontSize: 26 },
};

const ASPECT = 178 / 64;

// CS2 Premier rating bands — Valve's progression (gray → blue → purple →
// pink → red → gold) pulled into clownify's muted dark palette via
// color-mix: each tier hue is blended ~60% with --ink-700, so neighbouring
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

const ASSET_URL = "/icons/ranks/premier_rating_bg_large.svg";

export function CsRatingBadge({ rating, size = "sm", title = "Premier CS Rating" }) {
  if (rating == null) {
    return (
      <span style={{
        fontFamily: "var(--font-mono)",
        color: "var(--fg-3)",
        fontSize: (SIZES[size]?.fontSize ?? 12) - 1,
      }}>—</span>
    );
  }
  const { height, fontSize } = SIZES[size];
  const width = Math.round(height * ASPECT);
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
          backgroundColor: tierColor(rating),
          WebkitMaskImage: `url(${ASSET_URL})`,
          maskImage: `url(${ASSET_URL})`,
          WebkitMaskRepeat: "no-repeat",
          maskRepeat: "no-repeat",
          WebkitMaskSize: "100% 100%",
          maskSize: "100% 100%",
        }}
      />
      <span
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          // Artwork's parallelogram cants right — nudge the number slightly
          // right of geometric centre so it sits inside the colored panel.
          paddingLeft: Math.round(height * 0.18),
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
        {rating.toLocaleString()}
      </span>
    </div>
  );
}
