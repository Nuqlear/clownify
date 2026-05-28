// Skin display helpers: tier → CS2-rarity colour, the wear-condition tag, and
// splitting "AK-47 | Redline" into the weapon line + skin line (the CS gambling
// card layout: dim weapon on top, bold skin name below).

export const TIER_COLOR = {
  1: "#b0c3d9", // Consumer (white)
  2: "#5e98d9", // Industrial (light blue)
  3: "#4b69ff", // Mil-Spec (blue)
  4: "#8847ff", // Restricted (purple)
  5: "#d32ce6", // Classified (pink)
  6: "#eb4b4b", // Covert (red)
  7: "#ffd700", // Knife / Glove / Contraband (gold)
};

export function tierColor(tier) {
  return TIER_COLOR[tier] ?? "var(--border)";
}

// User-facing label for an internal tier (CS rarity names). Tier 7 is the
// knife / glove / contraband "gold" pool.
export const TIER_LABEL = {
  1: "Consumer",
  2: "Industrial",
  3: "Mil-Spec",
  4: "Restricted",
  5: "Classified",
  6: "Covert",
  7: "Gold",
};

export function tierLabel(tier) {
  return TIER_LABEL[tier] ?? `Tier ${tier}`;
}

// CS2 wear-condition buckets, best (lowest float, priciest) → worst. Used by
// the upgrade float picker: a better condition costs more and lowers the odds.
export const WEAR_ORDER = ["FN", "MW", "FT", "WW", "BS"];
export const WEAR_LABEL = {
  FN: "Factory New",
  MW: "Minimal Wear",
  FT: "Field-Tested",
  WW: "Well-Worn",
  BS: "Battle-Scarred",
};

// CS2 wear-condition short tag from a wear float.
export function wearTag(wear) {
  if (wear == null) return null;
  if (wear < 0.07) return "FN";
  if (wear < 0.15) return "MW";
  if (wear < 0.38) return "FT";
  if (wear < 0.45) return "WW";
  return "BS";
}

// "AK-47 | Redline" → { weapon: "AK-47", skin: "Redline" }.
// Knives keep their ★: "★ Karambit | Doppler" → { weapon: "★ Karambit", skin: "Doppler" }.
export function splitSkinName(displayName) {
  const i = (displayName ?? "").indexOf(" | ");
  if (i === -1) return { weapon: displayName ?? "", skin: "" };
  return { weapon: displayName.slice(0, i), skin: displayName.slice(i + 3) };
}
