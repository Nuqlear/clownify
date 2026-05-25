// Single-select vote picker — a compact trigger button + popover list of
// candidates. Mirrors the PlayerMultiSelect popover shell, but single-choice:
// clicking a candidate casts (or, if it's the current pick, retracts) the
// vote. Used by the Crown & Clown tab, one per category.

import { useEffect, useRef, useState } from "react";

import { Avatar } from "../ui/Avatar.jsx";
import { Icon } from "../ui/Icon.jsx";
import { displayName } from "../../lib/format.js";

export function VotePicker({ candidates, value, onPick, disabled = false, placeholder = "vote" }) {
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

  const byId = new Map(candidates.map((p) => [p.steam_id, p]));
  const picked = value ? byId.get(value) : null;

  const choose = (id) => {
    onPick(id === value ? null : id); // re-picking your current vote clears it
    setOpen(false);
  };

  return (
    <div ref={rootRef} style={{ position: "relative" }}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((o) => !o)}
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 7,
          padding: "5px 9px",
          background: picked ? "var(--surface-2)" : "var(--surface-1)",
          border: "1px solid " + (open ? "var(--border-strong)" : "var(--border)"),
          borderRadius: "var(--radius-sm)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-sans)",
          fontSize: 12,
          cursor: disabled ? "not-allowed" : "pointer",
          opacity: disabled ? 0.5 : 1,
          maxWidth: "100%",
        }}
      >
        {picked ? (
          <>
            <Avatar player={picked} size={18} />
            <span
              style={{
                maxWidth: 96,
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}
            >
              {displayName(picked)}
            </span>
          </>
        ) : (
          <span style={{ color: "var(--fg-2)" }}>{placeholder}</span>
        )}
        <Icon name="chevronD" size={11} style={{ color: "var(--fg-3)" }} />
      </button>

      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            left: 0,
            width: 230,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 6,
            zIndex: 20,
          }}
        >
          {picked && (
            <div
              onClick={() => {
                onPick(null);
                setOpen(false);
              }}
              style={{
                padding: "7px 8px",
                marginBottom: 2,
                borderRadius: "var(--radius-sm)",
                cursor: "pointer",
                fontFamily: "var(--font-mono)",
                fontSize: 11,
                color: "var(--fg-3)",
                textTransform: "uppercase",
                letterSpacing: "0.06em",
              }}
            >
              ✕ clear vote
            </div>
          )}
          <div style={{ maxHeight: 260, overflowY: "auto" }}>
            {candidates.map((p) => (
              <PickRow
                key={p.steam_id}
                player={p}
                checked={p.steam_id === value}
                onClick={() => choose(p.steam_id)}
              />
            ))}
            {candidates.length === 0 && (
              <div
                style={{
                  padding: 16,
                  textAlign: "center",
                  color: "var(--fg-3)",
                  fontSize: 12,
                  fontFamily: "var(--font-mono)",
                }}
              >
                no one to vote for
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function PickRow({ player, checked, onClick }) {
  const [hover, setHover] = useState(false);
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: "flex",
        alignItems: "center",
        gap: 9,
        padding: "7px 8px",
        borderRadius: "var(--radius-sm)",
        background: hover || checked ? "var(--surface-2)" : "transparent",
        cursor: "pointer",
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
    >
      <Avatar player={player} size={22} />
      <span style={{ flex: 1, minWidth: 0, fontSize: 13, color: "var(--fg-1)" }}>
        {displayName(player)}
      </span>
      {checked && <span style={{ color: "var(--accent)", fontSize: 13, fontWeight: 700 }}>✓</span>}
    </div>
  );
}
