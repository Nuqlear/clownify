// Single-player picker — trigger button (avatar + name + chevron) opening
// a popover with one player per row. Click a row to select and close.
//
// Use for "pick one player" interactions (e.g. head-to-head). For "pick
// many" use PlayerMultiSelect.

import { useEffect, useRef, useState } from "react";
import { Avatar } from "./ui/Avatar.jsx";
import { Icon } from "./ui/Icon.jsx";
import { aliasTag, displayName } from "../lib/format.js";

// Team-identity color for a player's match-start side. Same palette the
// scoreboard + match header use, so a player coloured orange here is
// visually the same player coloured orange in the scoreboard.
function sideColor(side) {
  if (side === "T") return "var(--orange-400)";
  if (side === "CT") return "var(--info)";
  return "var(--fg-1)";
}

export function SinglePlayerPicker({
  players,
  value,
  onChange,
  align = "left",
  size = "md",     // "md" = larger trigger for hero placements; "sm" for inline
  emptyLabel = "pick a player",
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const selected = (players ?? []).find((p) => p.steam_id === value);

  return (
    <div ref={rootRef} style={{ position: "relative", display: "inline-block" }}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        style={{
          display: "inline-flex",
          flexDirection: align === "right" ? "row-reverse" : "row",
          alignItems: "center",
          gap: 10,
          padding: size === "md" ? "8px 12px" : "5px 10px",
          background: open ? "var(--surface-2)" : "var(--surface-1)",
          border: "1px solid " + (open ? "var(--border-strong)" : "var(--border)"),
          borderRadius: "var(--radius-md)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-sans)",
          fontSize: size === "md" ? 14 : 13,
          cursor: "pointer",
        }}
      >
        {selected ? (
          <>
            <Avatar player={selected} size={size === "md" ? 36 : 22} />
            <div style={{ display: "flex", flexDirection: "column", gap: 1, alignItems: align === "right" ? "flex-end" : "flex-start", minWidth: 0 }}>
              <span style={{ fontWeight: 500, color: sideColor(selected.side_start) }}>
                {displayName(selected)}
              </span>
              {aliasTag(selected) && (
                <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
                  aka {aliasTag(selected)}
                </span>
              )}
            </div>
          </>
        ) : (
          <span style={{ color: "var(--fg-3)" }}>{emptyLabel}</span>
        )}
        <Icon name="chevronD" size={12} style={{ color: "var(--fg-3)" }} />
      </button>

      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            [align]: 0,
            minWidth: 240,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 4,
            zIndex: 30,
            maxHeight: 320,
            overflowY: "auto",
          }}
        >
          {(players ?? []).map((p) => (
            <PlayerRow
              key={p.steam_id}
              player={p}
              active={p.steam_id === value}
              onClick={() => {
                onChange(p.steam_id);
                setOpen(false);
              }}
            />
          ))}
          {(players ?? []).length === 0 && (
            <div style={{ padding: 14, color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 12 }}>
              no players
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function PlayerRow({ player, active, onClick }) {
  const [hover, setHover] = useState(false);
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: "grid",
        gridTemplateColumns: "auto 1fr",
        gap: 10,
        alignItems: "center",
        padding: "7px 10px",
        borderRadius: "var(--radius-sm)",
        background: active
          ? "color-mix(in oklab, var(--accent) 16%, transparent)"
          : hover
            ? "var(--surface-2)"
            : "transparent",
        cursor: "pointer",
      }}
    >
      <Avatar player={player} size={26} />
      <div style={{ display: "flex", flexDirection: "column", minWidth: 0 }}>
        <span style={{ fontSize: 13, color: sideColor(player.side_start), fontWeight: 500 }}>
          {displayName(player)}
        </span>
        {aliasTag(player) && (
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
            aka {aliasTag(player)}
          </span>
        )}
      </div>
    </div>
  );
}
