// Single-select polarity filter — trigger button + popover, themed to match
// RoundFilter / PlayerMultiSelect. Each option carries the polarity's
// signature icon + color so the chrome reads at a glance.
//
// Values: "all" | "positive" | "lowlight" | "neutral". Pass the current
// value + onChange(next).

import { useEffect, useRef, useState } from "react";
import { Icon } from "./ui/Icon.jsx";
import { polarityTone } from "./MatchCard.jsx";

const OPTIONS = [
  { value: "all",      label: "all",        polarity: null },
  { value: "positive", label: "highlights", polarity: "positive" },
  { value: "lowlight", label: "lowlights",  polarity: "lowlight" },
  { value: "neutral",  label: "neutral",    polarity: "neutral" },
];

function toneFor(polarity) {
  if (polarity == null) return { icon: "filter", color: "var(--fg-2)" };
  return polarityTone(polarity);
}

export function PolarityFilter({ value, onChange, align = "left" }) {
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

  const current = OPTIONS.find((o) => o.value === value) ?? OPTIONS[0];
  const tone = toneFor(current.polarity);
  const isDefault = current.value === "all";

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
          background: open || !isDefault ? "var(--surface-2)" : "var(--surface-1)",
          border: "1px solid " + (open ? "var(--border-strong)" : "var(--border)"),
          borderRadius: "var(--radius-md)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-sans)",
          fontSize: 13,
          cursor: "pointer",
        }}
      >
        <Icon name={tone.icon} size={14} style={{ color: tone.color }} />
        <span style={{ color: isDefault ? "var(--fg-2)" : "var(--fg-1)" }}>
          {current.label}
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
          {OPTIONS.map((o) => (
            <PolarityRow
              key={o.value}
              option={o}
              checked={o.value === value}
              onClick={() => { onChange(o.value); setOpen(false); }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function PolarityRow({ option, checked, onClick }) {
  const [hover, setHover] = useState(false);
  const tone = toneFor(option.polarity);
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: "grid",
        gridTemplateColumns: "16px 1fr",
        gap: 10,
        alignItems: "center",
        padding: "7px 8px",
        borderRadius: "var(--radius-sm)",
        background: hover ? "var(--surface-2)" : "transparent",
        cursor: "pointer",
      }}
    >
      <Icon name={tone.icon} size={13} style={{ color: tone.color }} />
      <span
        style={{
          fontSize: 13,
          color: checked ? "var(--fg-0)" : "var(--fg-1)",
          fontWeight: checked ? 600 : 400,
        }}
      >
        {option.label}
      </span>
    </div>
  );
}
