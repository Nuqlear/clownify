// One skin card, styled after CS gambling sites: a rarity-coloured glow rising
// from a coloured bottom bar, the weapon type dimmed above the bold skin name,
// and wear / info tags in the corner. Used across inventory, case contents,
// the upgrade pickers, and the open reveal.

import { WeaponIcon } from "../ui/WeaponIcon.jsx";
import { Coin } from "../ui/Coin.jsx";
import { tierColor, wearTag, splitSkinName } from "../../lib/tiers.js";
import { fmtCoins } from "../../lib/format.js";

export function SkinArt({ catalog, size = 84 }) {
  return (
    <div style={{ height: size, display: "flex", alignItems: "center", justifyContent: "center", color: "var(--fg-2)" }}>
      {catalog.image_url ? (
        <img
          src={catalog.image_url}
          alt={catalog.display_name}
          loading="lazy"
          style={{ maxHeight: size, maxWidth: "100%", objectFit: "contain", filter: "drop-shadow(0 4px 10px rgba(0,0,0,0.45))" }}
        />
      ) : (
        <WeaponIcon weapon={catalog.weapon_name} size={Math.round(size * 0.5)} />
      )}
    </div>
  );
}

function CornerTag({ children, tone }) {
  return (
    <span
      style={{
        fontFamily: "var(--font-mono)",
        fontSize: 10,
        letterSpacing: "0.04em",
        padding: "2px 6px",
        borderRadius: 4,
        background: "rgba(0,0,0,0.35)",
        color: tone ?? "var(--fg-2)",
        backdropFilter: "blur(2px)",
      }}
    >
      {children}
    </span>
  );
}

export function SkinTile({
  catalog,
  wear,
  price,
  stattrak,
  equipped,
  chance,
  selected,
  onClick,
  footer,
  artSize = 92,
}) {
  const color = tierColor(catalog.tier);
  const { weapon, skin } = splitSkinName(catalog.display_name);
  const tag = wearTag(wear);
  return (
    <div
      onClick={onClick}
      style={{
        position: "relative",
        borderRadius: "var(--radius-md)",
        border: "1px solid " + (selected ? "var(--accent)" : "var(--border)"),
        boxShadow: selected ? "0 0 0 1px var(--accent)" : "none",
        background: `radial-gradient(120% 78% at 50% 118%, color-mix(in oklab, ${color} 34%, transparent) 0%, var(--surface-1) 62%)`,
        overflow: "hidden",
        cursor: onClick ? "pointer" : "default",
        display: "flex",
        flexDirection: "column",
      }}
    >
      {/* rarity bottom bar */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: 3, background: color }} />

      {/* corner tags */}
      <div style={{ position: "absolute", top: 8, right: 8, display: "flex", gap: 4 }}>
        {tag && <CornerTag>{tag}</CornerTag>}
      </div>
      {stattrak && (
        <div style={{ position: "absolute", top: 8, left: 8 }}>
          <CornerTag tone="#cf6a32">ST™</CornerTag>
        </div>
      )}

      <div style={{ padding: "16px 12px 6px" }}>
        <SkinArt catalog={catalog} size={artSize} />
      </div>
      <div style={{ padding: "0 12px 12px" }}>
        <div style={{ fontFamily: "var(--font-mono)", fontSize: 10.5, color: "var(--fg-3)", textTransform: "uppercase", letterSpacing: "0.05em", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
          {weapon}
        </div>
        <div style={{ fontSize: 13, color: "var(--fg-0)", fontWeight: 500, lineHeight: 1.25, minHeight: 32 }}>
          {skin || weapon}
        </div>
        <div style={{ marginTop: 4, display: "flex", gap: 10, alignItems: "center", fontFamily: "var(--font-mono)", fontSize: 12 }}>
          {price != null && (
            <span style={{ color: "var(--fg-1)" }}>
              <Coin /> {fmtCoins(price)}
            </span>
          )}
          {chance != null && <span style={{ color }}>{chance}</span>}
          {equipped && <span style={{ color: "var(--accent)" }}>equipped</span>}
        </div>
        {footer && <div style={{ marginTop: 10 }}>{footer}</div>}
      </div>
    </div>
  );
}
