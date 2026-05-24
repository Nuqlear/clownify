// Map multi-select — trigger-button + checkbox popover, same interaction as
// the PlayerMultiSelect / RoundFilter shared filters. Selecting nothing means
// "any map". Used by the Players table and the Records page so map filtering
// looks identical across views.

import { useEffect, useRef, useState } from "react";

import { Icon } from "./ui/Icon.jsx";
import { MAP_SLUGS, mapMeta } from "../lib/maps.js";

export function MapMultiSelect({ selected, onChange }) {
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

  const toggle = (slug) => {
    onChange(selected.includes(slug) ? selected.filter((s) => s !== slug) : [...selected, slug]);
  };

  const label =
    selected.length === 0
      ? "any map"
      : selected.length === 1
        ? selected[0]
        : `${selected.length} maps`;

  return (
    <div
      ref={rootRef}
      style={{ position: "relative", display: "flex", flexDirection: "column", gap: 4 }}
    >
      <Eyebrow>maps</Eyebrow>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        style={{
          ...selectStyle,
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 8,
          minWidth: 130,
          textAlign: "left",
        }}
      >
        <span>{label}</span>
        <Icon name="chevronD" size={12} style={{ color: "var(--fg-3)" }} />
      </button>
      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 4px)",
            left: 0,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 6,
            zIndex: 20,
            minWidth: 180,
          }}
        >
          {selected.length > 0 && (
            <button
              type="button"
              onClick={() => onChange([])}
              style={{
                width: "100%",
                background: "none",
                border: "none",
                padding: "6px 8px",
                fontFamily: "var(--font-mono)",
                fontSize: 10,
                color: "var(--fg-3)",
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                cursor: "pointer",
                textAlign: "left",
              }}
            >
              clear ({selected.length})
            </button>
          )}
          {MAP_SLUGS.map((slug) => {
            const meta = mapMeta(slug);
            const checked = selected.includes(slug);
            return (
              <div
                key={slug}
                onClick={() => toggle(slug)}
                style={{
                  display: "grid",
                  gridTemplateColumns: "16px 1fr",
                  gap: 10,
                  alignItems: "center",
                  padding: "6px 8px",
                  borderRadius: "var(--radius-sm)",
                  cursor: "pointer",
                  background: checked ? "var(--surface-2)" : "transparent",
                }}
                onMouseEnter={(e) => {
                  if (!checked) e.currentTarget.style.background = "var(--surface-2)";
                }}
                onMouseLeave={(e) => {
                  if (!checked) e.currentTarget.style.background = "transparent";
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
                <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: meta.color }}>
                  {slug}
                </span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Eyebrow({ children }) {
  return (
    <div
      style={{
        fontFamily: "var(--font-mono)",
        fontSize: 10,
        color: "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
        marginBottom: 4,
      }}
    >
      {children}
    </div>
  );
}

const selectStyle = {
  appearance: "none",
  WebkitAppearance: "none",
  background: "var(--surface-2)",
  border: "1px solid var(--border)",
  borderRadius: "var(--radius-xs)",
  color: "var(--fg-1)",
  fontFamily: "var(--font-mono)",
  fontSize: 12,
  padding: "6px 10px",
  cursor: "pointer",
  outline: "none",
};
