// Real Valve weapon glyphs. The SVGs in /icons/weapons/ are extracted from
// the CS2 game files (via Juknum/counter-strike-icons) and rewritten to
// fill="currentColor", so we tint them by inheriting CSS color.
//
// We can't use a plain <img src="…svg"> because <img> doesn't inherit text
// color. We *can* use a CSS mask-image: that loads the SVG silhouette as a
// shape and fills it with `background-color: currentColor`. This avoids the
// fetch+parse cost of inlining the SVG and keeps the public folder layout
// stable.

import { weaponIconSlug, weaponMeta } from "../../lib/weapons.js";

// Valve's panorama SVGs aren't a single aspect — they ship per-asset
// viewBoxes. Forcing every glyph into the rifle's 88.5×32 (~2.77:1) box
// stretched the mask area for grenades and pistols, creating dead space
// around the silhouette in inline contexts.
//
// `size` is the height. width = size × aspect, where aspect is the natural
// SVG aspect for that weapon family. The numbers come from inspecting the
// extracted Juknum/counter-strike-icons assets.
const ASPECTS_BY_CATEGORY = {
  rifle:      88.5 / 32,   // long body + magazine + stock
  sniper:     88.5 / 32,
  smg:        88.5 / 32,
  shotgun:    88.5 / 32,
  machinegun: 88.5 / 32,
  pistol:     88.5 / 32,
  knife:      88.5 / 32,
  taser:      88.5 / 32,
  nade:       1,           // grenades ship in ~square viewBoxes (15..30 × 32)
  world:      1,
  unknown:    1,
};

// Per-slug overrides for cases where the category aspect is wrong.
const ASPECT_OVERRIDES = {
  smokegrenade: 15 / 32,
  smoke:        15 / 32,
  molotov:      22 / 32,
  incgrenade:   22 / 32,
  incendiary:   22 / 32,
  flashbang:    30 / 32,
  hegrenade:    25 / 33,
  decoy:        30 / 32,
  c4:           1,
  planted_c4:   1,
};

export function WeaponIcon({ weapon, size = 14, title, style }) {
  const slug = weaponIconSlug(weapon);
  if (!slug) return null;
  const aspect = ASPECT_OVERRIDES[slug] ?? ASPECTS_BY_CATEGORY[weaponMeta(weapon).category] ?? 1;
  const width = Math.max(1, Math.round(size * aspect));
  const url = `/icons/weapons/${slug}.svg`;
  return (
    <span
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      style={{
        display: "inline-block",
        width,
        height: size,
        backgroundColor: "currentColor",
        WebkitMaskImage: `url(${url})`,
        maskImage: `url(${url})`,
        WebkitMaskRepeat: "no-repeat",
        maskRepeat: "no-repeat",
        WebkitMaskPosition: "center",
        maskPosition: "center",
        WebkitMaskSize: "contain",
        maskSize: "contain",
        verticalAlign: "middle",
        flexShrink: 0,
        ...style,
      }}
    />
  );
}

// Deathnotice / tag icons (HS, no-scope, penetrate, smoke-kill, blind, jump).
// Same trick — masked SVGs tinted by currentColor.
export function TagIcon({ name, size = 12, title, style }) {
  if (!name) return null;
  const url = `/icons/tags/${name}.svg`;
  return (
    <span
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      style={{
        display: "inline-block",
        width: size,
        height: size,
        backgroundColor: "currentColor",
        WebkitMaskImage: `url(${url})`,
        maskImage: `url(${url})`,
        WebkitMaskRepeat: "no-repeat",
        maskRepeat: "no-repeat",
        WebkitMaskPosition: "center",
        maskPosition: "center",
        WebkitMaskSize: "contain",
        maskSize: "contain",
        verticalAlign: "middle",
        flexShrink: 0,
        ...style,
      }}
    />
  );
}
