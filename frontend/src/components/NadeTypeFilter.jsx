// Grenade type multi-select — trigger button + popover checkbox list.
// Same chrome as RoundFilter / PlayerMultiSelect; lives next to them on the
// Nades tab and pairs visually with the other two filter buttons.

import { useEffect, useRef, useState } from "react";
import { Icon } from "./ui/Icon.jsx";
import { WeaponIcon } from "./ui/WeaponIcon.jsx";

// Slug of the grenade icon shown in the trigger button. Picks whichever
// type is currently selected (single-select shortcut for the common case);
// otherwise falls back to HE.
function triggerSlug(selectedValues) {
  if (selectedValues.length === 1) return selectedValues[0];
  return "hegrenade";
}

export function NadeTypeFilter({
  options,        // [{ value: "smoke", label: "smoke", color: "..." }, …]
  selected,       // Set<string> | string[]
  onChange,       // (Set<string>) => void  — receives a Set
  align = "left",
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

  // Normalise selected to a Set so callers can pass either.
  const sel = selected instanceof Set ? selected : new Set(selected ?? []);

  const toggle = (value) => {
    const next = new Set(sel);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    onChange(next);
  };

  const triggerLabel = sel.size === 0
    ? "all types"
    : sel.size === 1
      ? options.find((o) => o.value === [...sel][0])?.label ?? "1 type"
      : `${sel.size} types`;

  return (
    <div ref={rootRef} style={{ position: "relative" }}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 8,
          padding: "6px 12px 6px 8px",
          background: open || sel.size ? "var(--surface-2)" : "var(--surface-1)",
          border: "1px solid " + (open ? "var(--border-strong)" : "var(--border)"),
          borderRadius: "var(--radius-md)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-sans)",
          fontSize: 13,
          cursor: "pointer",
        }}
      >
        <span style={{ color: "var(--fg-2)", display: "inline-flex" }}>
          <WeaponIcon weapon={triggerSlug([...sel])} size={14} />
        </span>
        <span style={{ color: sel.size ? "var(--fg-1)" : "var(--fg-2)" }}>
          {triggerLabel}
        </span>
        <Icon name="chevronD" size={12} style={{ color: "var(--fg-3)" }} />
      </button>

      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            [align]: 0,
            width: 200,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 6,
            zIndex: 20,
          }}
        >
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
            <span>grenade types</span>
            {sel.size > 0 && (
              <button
                type="button"
                onClick={() => onChange(new Set())}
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

          <div>
            {options.map((opt) => (
              <TypeRow
                key={opt.value}
                option={opt}
                checked={sel.has(opt.value)}
                onClick={() => toggle(opt.value)}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function TypeRow({ option, checked, onClick }) {
  const [hover, setHover] = useState(false);
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: "grid",
        gridTemplateColumns: "16px 20px 1fr",
        gap: 10,
        alignItems: "center",
        padding: "5px 8px",
        borderRadius: "var(--radius-sm)",
        background: hover ? "var(--surface-2)" : "transparent",
        cursor: "pointer",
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
      <span style={{ color: option.color ?? "var(--fg-2)", display: "inline-flex" }}>
        <WeaponIcon weapon={option.value} size={16} />
      </span>
      <span style={{ fontFamily: "var(--font-sans)", fontSize: 13, color: "var(--fg-1)" }}>
        {option.label}
      </span>
    </div>
  );
}
