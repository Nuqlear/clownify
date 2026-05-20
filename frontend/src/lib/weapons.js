// Weapon metadata used across MatchDetail tabs.
//
// awpy emits the internal Source weapon names ("weapon_ak47", "ak47",
// "usp_silencer", etc.). The catalog below normalises everything to a short
// slug + category + display label. Categories let us render a tiny glyph in
// the kills table instead of a long string; the label is the fallback when no
// glyph fits.

const RAW_ALIASES = {
  weapon_knife: "knife",
  weapon_knife_t: "knife",
  weapon_knife_ct: "knife",
  weapon_taser: "taser",
};

const CATALOG = {
  // Pistols
  glock:           { label: "Glock", category: "pistol" },
  hkp2000:         { label: "P2000", category: "pistol" },
  usp_silencer:    { label: "USP-S", category: "pistol" },
  p250:            { label: "P250", category: "pistol" },
  tec9:            { label: "Tec-9", category: "pistol" },
  fiveseven:       { label: "Five-SeveN", category: "pistol" },
  cz75a:           { label: "CZ-75", category: "pistol" },
  deagle:          { label: "Deagle", category: "pistol" },
  revolver:        { label: "R8", category: "pistol" },
  elite:           { label: "Dual Berettas", category: "pistol" },

  // SMGs
  mac10:           { label: "MAC-10", category: "smg" },
  mp9:             { label: "MP9", category: "smg" },
  mp7:             { label: "MP7", category: "smg" },
  mp5sd:           { label: "MP5-SD", category: "smg" },
  ump45:           { label: "UMP-45", category: "smg" },
  p90:             { label: "P90", category: "smg" },
  bizon:           { label: "PP-Bizon", category: "smg" },

  // Rifles
  ak47:            { label: "AK-47", category: "rifle" },
  m4a1:            { label: "M4A4", category: "rifle" },
  m4a4:            { label: "M4A4", category: "rifle" },
  m4a1_silencer:   { label: "M4A1-S", category: "rifle" },
  famas:           { label: "FAMAS", category: "rifle" },
  galilar:         { label: "Galil AR", category: "rifle" },
  aug:             { label: "AUG", category: "rifle" },
  sg556:           { label: "SG 553", category: "rifle" },

  // Snipers
  ssg08:           { label: "SSG-08", category: "sniper" },
  awp:             { label: "AWP", category: "sniper" },
  scar20:          { label: "SCAR-20", category: "sniper" },
  g3sg1:           { label: "G3SG1", category: "sniper" },

  // Heavy
  nova:            { label: "Nova", category: "shotgun" },
  xm1014:          { label: "XM1014", category: "shotgun" },
  sawedoff:        { label: "Sawed-Off", category: "shotgun" },
  mag7:            { label: "MAG-7", category: "shotgun" },
  m249:            { label: "M249", category: "machinegun" },
  negev:           { label: "Negev", category: "machinegun" },

  // Misc
  knife:           { label: "Knife", category: "knife" },
  taser:           { label: "Zeus", category: "taser" },
  zeus:            { label: "Zeus", category: "taser" },
  zeus_x27:        { label: "Zeus", category: "taser" },

  // Grenades (rarely show up as kill weapon but possible)
  hegrenade:       { label: "HE", category: "nade" },
  flashbang:       { label: "Flash", category: "nade" },
  smokegrenade:    { label: "Smoke", category: "nade" },
  molotov:         { label: "Molotov", category: "nade" },
  incgrenade:      { label: "Incendiary", category: "nade" },
  inferno:         { label: "Fire", category: "nade" },
  decoy:           { label: "Decoy", category: "nade" },

  // Environment
  world:           { label: "world", category: "world" },
  planted_c4:      { label: "C4", category: "nade" },
};

const FALLBACK = { label: "—", category: "unknown" };

export function weaponMeta(raw) {
  if (!raw) return FALLBACK;
  let key = String(raw).toLowerCase().trim();
  if (key in RAW_ALIASES) key = RAW_ALIASES[key];
  if (key.startsWith("weapon_")) key = key.slice(7);
  return CATALOG[key] || { label: raw, category: "unknown" };
}

// Short tag suitable for table cells: 4–6 chars.
export function weaponTag(raw) {
  return weaponMeta(raw).label;
}

// Map an awpy weapon name to the Valve SVG slug shipped in
// frontend/public/icons/weapons/. The slugs match Valve's panorama asset
// filenames; aliases below cover the names awpy/CS2 sometimes emit.
const ICON_SLUG_ALIASES = {
  m4a4: "m4a1",          // awpy uses both — Valve's filename is m4a1
  usp: "usp_silencer",
  smoke: "smokegrenade",
  zeus: "taser",
  zeus_x27: "taser",
  knife_t: "knife",
  bayonet: "knife",
};

export function weaponIconSlug(raw) {
  if (!raw) return null;
  let s = String(raw).toLowerCase().trim();
  if (s.startsWith("weapon_")) s = s.slice(7);
  if (s in ICON_SLUG_ALIASES) s = ICON_SLUG_ALIASES[s];
  return s;
}

// Default 64-tick CS2 demos. Build a per-round time-base so we can convert
// any tick to mm:ss within that round. We approximate round_start_tick as
// the minimum known tick across kills/grenades/bomb-plant for the round —
// awpy doesn't expose start_tick after persistence.
export const TICK_RATE = 64;

export function buildRoundClocks(match) {
  const byRound = new Map();
  const seed = (rn, tick) => {
    if (!Number.isFinite(rn) || !Number.isFinite(tick)) return;
    const cur = byRound.get(rn);
    if (cur === undefined || tick < cur) byRound.set(rn, tick);
  };
  for (const k of match.kills ?? [])     seed(k.round_number, k.tick);
  for (const g of match.grenades ?? [])  seed(g.round_number, g.tick_throw);
  for (const r of match.rounds ?? []) {
    if (r.bomb_plant_tick != null) seed(r.round_number, r.bomb_plant_tick);
    if (r.defuse_tick != null)     seed(r.round_number, r.defuse_tick);
  }
  return byRound;
}

export function tickToClock(tick, roundNumber, clocks) {
  if (!clocks || tick == null || roundNumber == null) return "—";
  const start = clocks.get(roundNumber);
  if (start == null) return "—";
  const sec = Math.max(0, Math.round((tick - start) / TICK_RATE));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

// True if we have at least one event for the round, so the clock is meaningful.
export function hasClock(roundNumber, clocks) {
  return clocks && clocks.has(roundNumber);
}
