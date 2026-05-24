// Inline SVG icon set. Render with `currentColor` so the icon
// tints itself from its surrounding text color. 24×24 viewBox,
// 1.5 px stroke to match the kit's hairline rule.
//
// Keep this set small — the kit's "reach for Lucide" guidance is fine in
// theory but we'd rather not pull a 200 kB icon package into the bundle
// when 30 hand-picked glyphs cover every screen we ship.

const PATHS = {
  dashboard:  <><rect x="3" y="3" width="7" height="9"/><rect x="14" y="3" width="7" height="5"/><rect x="14" y="12" width="7" height="9"/><rect x="3" y="16" width="7" height="5"/></>,
  list:       <path d="M4 5h16M4 12h16M4 19h16"/>,
  users:      <><circle cx="9" cy="8" r="3"/><path d="M3 20c1-3 3-5 6-5s5 2 6 5"/><circle cx="17" cy="8" r="3"/></>,
  trophy:     <><path d="M5 4h14v5a7 7 0 0 1-14 0z"/><path d="M9 19h6M12 14v5"/><path d="M5 6H3v2a3 3 0 0 0 3 3"/><path d="M19 6h2v2a3 3 0 0 1-3 3"/></>,
  calendar:   <><rect x="3" y="5" width="18" height="16" rx="1"/><path d="M3 10h18M8 3v4M16 3v4"/></>,
  clown:      <><circle cx="12" cy="13" r="8"/><circle cx="12" cy="13" r="1.6" fill="currentColor"/><circle cx="9" cy="11" r="0.9" fill="currentColor"/><circle cx="15" cy="11" r="0.9" fill="currentColor"/><path d="M9 17c1-1 2-1.4 3-1.4s2 .4 3 1.4"/><path d="M8 6l4-3 4 3"/></>,
  search:     <><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></>,
  refresh:    <><path d="M4 12a8 8 0 0 1 14-5.3L21 4"/><path d="M21 4v6h-6"/><path d="M20 12a8 8 0 0 1-14 5.3L3 20"/><path d="M3 20v-6h6"/></>,
  chevronR:   <path d="m9 6 6 6-6 6"/>,
  chevronL:   <path d="m15 18-6-6 6-6"/>,
  chevronD:   <path d="m6 9 6 6 6-6"/>,
  arrowUp:    <path d="M12 19V5M5 12l7-7 7 7"/>,
  arrowDown:  <path d="M12 5v14M19 12l-7 7-7-7"/>,
  arrowL:     <path d="m15 18-6-6 6-6"/>,
  filter:     <path d="M3 5h18l-7 9v6l-4-2v-4z"/>,
  plus:       <path d="M12 5v14M5 12h14"/>,
  bell:       <><path d="M6 8a6 6 0 1 1 12 0c0 6 3 7 3 7H3s3-1 3-7"/><path d="M10 19a2 2 0 0 0 4 0"/></>,
  settings:   <><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3h.1a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8v.1a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></>,
  crosshair:  <><circle cx="12" cy="12" r="9"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/></>,
  bolt:       <path d="M13 2 4 14h7l-1 8 9-12h-7z"/>,
  swords:     <><path d="M14 5l5 5-9 9H5v-5z"/><path d="M10 5 5 10l9 9h5v-5z"/></>,
  ext:        <path d="M7 17 17 7M9 7h8v8"/>,
  user:       <><circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/></>,
  map:        <><path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z"/><path d="M9 4v16M15 6v16"/></>,
  economy:    <><circle cx="12" cy="12" r="9"/><path d="M12 7v10M9 9h4.5a2 2 0 0 1 0 4H9M9 13h5"/></>,
  rounds:     <path d="M3 12h4l3-8 4 16 3-8h4"/>,
  info:       <><circle cx="12" cy="12" r="9"/><path d="M12 8h.01M11 12h1v5h1"/></>,
  logout:     <><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/></>,
  flame:      <path d="M12 2c1 4 4 5 4 9a4 4 0 1 1-8 0c0-2 1-3 2-4-1 3 1 4 2 4 0-3-2-5 0-9z"/>,
  link:       <><path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1"/><path d="M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"/></>,
};

export function Icon({ name, size = 16, style, className }) {
  return (
    <svg
      width={size} height={size} viewBox="0 0 24 24"
      fill="none" stroke="currentColor" strokeWidth="1.5"
      strokeLinecap="round" strokeLinejoin="round"
      className={className} style={style}
      aria-hidden="true"
    >
      {PATHS[name] || <circle cx="12" cy="12" r="9"/>}
    </svg>
  );
}
