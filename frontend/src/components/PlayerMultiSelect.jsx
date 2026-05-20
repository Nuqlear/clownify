// Generic player multi-select — trigger button + searchable popover.
//
// FriendFilter and the per-match player filter (Highlights, Nades) all share
// this shell. Callers supply the player list and we render avatars + names,
// support search by alias / display_name / steam_id, and call onChange with
// the new array of steam_ids when the selection changes.
//
// Empty selection is shown as `emptyLabel` ("all friends", "all players",
// "any player"…); we never show "0 selected". Single selection shows the
// player's name; 2–3 selected stack avatars with combined names; 4+ shows
// a count.

import { useEffect, useRef, useState } from "react";
import { Avatar } from "./ui/Avatar.jsx";
import { Icon } from "./ui/Icon.jsx";
import { aliasTag, displayName } from "../lib/format.js";

export function PlayerMultiSelect({
  players,
  selected,
  onChange,
  emptyLabel = "all players",
  triggerIcon = "users",
  popoverHeader,
  align = "left",
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  const list = players ?? [];
  const byId = new Map(list.map((p) => [p.steam_id, p]));
  const selectedPlayers = (selected ?? []).map((id) => byId.get(id)).filter(Boolean);

  const filtered = list.filter((p) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return (
      (p.alias && p.alias.toLowerCase().includes(q)) ||
      (p.display_name && p.display_name.toLowerCase().includes(q)) ||
      (p.steam_id && String(p.steam_id).toLowerCase().includes(q))
    );
  });

  const toggle = (id) => {
    const sel = selected ?? [];
    onChange(sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id]);
  };

  return (
    <div ref={rootRef} style={{ position: "relative" }}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 10,
          padding: "6px 12px 6px 8px",
          background: open || (selected?.length ?? 0) ? "var(--surface-2)" : "var(--surface-1)",
          border: "1px solid " + (open ? "var(--border-strong)" : "var(--border)"),
          borderRadius: "var(--radius-md)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-sans)",
          fontSize: 13,
          cursor: "pointer",
          transition: "all var(--dur-fast) var(--ease-out)",
        }}
      >
        <Icon name={triggerIcon} size={14} style={{ color: "var(--fg-2)" }} />
        {(selected?.length ?? 0) === 0 ? (
          <span style={{ color: "var(--fg-2)" }}>{emptyLabel}</span>
        ) : (
          <>
            <div style={{ display: "flex" }}>
              {selectedPlayers.slice(0, 3).map((p, i) => (
                <div key={p.steam_id} style={{ marginLeft: i === 0 ? 0 : -6 }}>
                  <Avatar player={p} size={20} style={{ boxShadow: "0 0 0 2px var(--surface-2)" }} />
                </div>
              ))}
            </div>
            <span>
              {selected.length === 1
                ? displayName(selectedPlayers[0])
                : selected.length <= 3
                  ? selectedPlayers.map(displayName).join(" + ")
                  : `${selected.length} selected`}
            </span>
          </>
        )}
        <Icon name="chevronD" size={12} style={{ color: "var(--fg-3)" }} />
      </button>

      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            [align]: 0,
            width: 280,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 6,
            zIndex: 20,
          }}
        >
          <div style={{ position: "relative", padding: 2, paddingBottom: 6 }}>
            <Icon
              name="search"
              size={13}
              style={{
                position: "absolute",
                left: 12,
                top: "50%",
                transform: "translateY(-50%)",
                color: "var(--fg-3)",
                pointerEvents: "none",
              }}
            />
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={`search ${list.length} ${popoverHeader ?? "players"}`}
              style={{
                width: "100%",
                background: "var(--surface-2)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-xs)",
                color: "var(--fg-1)",
                fontFamily: "var(--font-sans)",
                fontSize: 13,
                padding: "7px 10px 7px 32px",
                outline: "none",
              }}
              onFocus={(e) => (e.target.style.borderColor = "var(--accent)")}
              onBlur={(e) => (e.target.style.borderColor = "var(--border)")}
            />
          </div>

          {popoverHeader && (
            <div
              style={{
                padding: "4px 8px",
                fontFamily: "var(--font-mono)",
                fontSize: 10,
                color: "var(--fg-3)",
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                display: "flex",
                justifyContent: "space-between",
              }}
            >
              <span>{popoverHeader}</span>
              {(selected?.length ?? 0) > 0 && (
                <button
                  type="button"
                  onClick={() => onChange([])}
                  style={{
                    background: "none",
                    border: "none",
                    padding: 0,
                    color: "var(--fg-3)",
                    fontFamily: "var(--font-mono)",
                    fontSize: 10,
                    textTransform: "uppercase",
                    letterSpacing: "0.08em",
                    cursor: "pointer",
                  }}
                >
                  clear
                </button>
              )}
            </div>
          )}

          <div style={{ maxHeight: 320, overflowY: "auto" }}>
            {filtered.map((p) => (
              <PlayerRow
                key={p.steam_id}
                player={p}
                checked={(selected ?? []).includes(p.steam_id)}
                onClick={() => toggle(p.steam_id)}
              />
            ))}
            {filtered.length === 0 && (
              <div
                style={{
                  padding: 20,
                  textAlign: "center",
                  color: "var(--fg-3)",
                  fontSize: 12,
                  fontFamily: "var(--font-mono)",
                }}
              >
                no players match &ldquo;{query}&rdquo;
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function PlayerRow({ player, checked, onClick }) {
  const [hover, setHover] = useState(false);
  const name = displayName(player);
  const alias = aliasTag(player);
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: "grid",
        gridTemplateColumns: "16px auto 1fr",
        gap: 10,
        alignItems: "center",
        padding: "7px 8px",
        borderRadius: "var(--radius-sm)",
        background: hover ? "var(--surface-2)" : "transparent",
        cursor: "pointer",
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
    >
      <div
        style={{
          width: 14,
          height: 14,
          borderRadius: 3,
          border: "1.5px solid " + (checked ? "var(--accent)" : "var(--border-strong)"),
          background: checked ? "var(--accent)" : "transparent",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transition: "all var(--dur-fast) var(--ease-out)",
        }}
      >
        {checked && (
          <svg viewBox="0 0 12 12" width="10" height="10">
            <path
              d="M2 6.5 L5 9 L10 3.5"
              fill="none"
              stroke="var(--on-accent)"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        )}
      </div>
      <Avatar player={player} size={24} />
      <div style={{ minWidth: 0 }}>
        <div style={{ fontSize: 13, color: "var(--fg-1)" }}>{name}</div>
        {alias && (
          <div style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
            aka {alias}
          </div>
        )}
      </div>
    </div>
  );
}
