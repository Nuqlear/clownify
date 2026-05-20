// Map slug → display label + signature color. awpy emits the canonical
// `de_*` form (e.g. "de_mirage"); the UI typically wants the bare slug for
// display.
//
// Radar layout PNGs live in `frontend/public/maps/` (served from `/maps/`)
// and are used inside the Map tab for tactical overview. They make poor
// identifiers at small sizes — for headers and match cards we render a
// themed color chip instead.

const META = {
  mirage:   { color: "#c5894a", bg: "#3a2a1a" },
  inferno:  { color: "#d44a2a", bg: "#3a1f17" },
  nuke:     { color: "#a8c44a", bg: "#262e18" },
  ancient:  { color: "#5aa470", bg: "#1a2d20" },
  anubis:   { color: "#d4a72a", bg: "#2e2510" },
  vertigo:  { color: "#7a8aa0", bg: "#1f2630" },
  dust2:    { color: "#c4a85a", bg: "#2e2818" },
  train:    { color: "#9a7050", bg: "#2a1e18" },
  overpass: { color: "#5a9c80", bg: "#1a2a26" },
};

const FALLBACK = { color: "#7a7a8a", bg: "#22222a" };

export function mapBaseSlug(rawMap) {
  if (!rawMap) return null;
  const lower = String(rawMap).toLowerCase();
  return lower.startsWith("de_") ? lower.slice(3) : lower;
}

export function mapMeta(rawMap) {
  const slug = mapBaseSlug(rawMap);
  if (!slug) return { label: "—", color: FALLBACK.color, bg: FALLBACK.bg };
  const m = META[slug] ?? FALLBACK;
  return { label: slug, color: m.color, bg: m.bg };
}

// Path to the radar PNG, for surfaces that genuinely want the tactical map
// (e.g. the Map tab, not feed thumbnails).
export function mapRadarImage(rawMap) {
  const slug = mapBaseSlug(rawMap);
  if (!slug) return null;
  return slug in META ? `/maps/de_${slug}.png` : null;
}

export const MAP_SLUGS = Object.keys(META);
