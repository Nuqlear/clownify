// Valve's panorama map veto badges, shipped per-map with their own colour
// palette (so currentColor tinting doesn't apply — render as plain <img>).
// Files live in frontend/public/icons/maps/<slug>.svg.

export function MapIcon({ map, size = 32, style, title }) {
  if (!map) return null;
  return (
    <img
      src={`/icons/maps/${map}.svg`}
      alt={title ?? map}
      title={title ?? map}
      width={size}
      height={size}
      style={{ flexShrink: 0, display: "inline-block", ...style }}
      onError={(e) => { e.currentTarget.style.visibility = "hidden"; }}
    />
  );
}
