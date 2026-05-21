// Date-range picker — quick-pick pills (All / 30d / 7d / Custom).
//
// Emits { since, until } as ISO strings (or null for open). The backend's
// date filter is exclusive on `until` and inclusive on `since`, so omitting
// `until` is the natural way to say "up to now". The Custom pill toggles a
// popover anchored to the pill row so opening it doesn't shift layout.

import { useEffect, useRef, useState } from "react";
import { FilterPill } from "./ui/SectionHeader.jsx";
import { DateField } from "./ui/DateField.jsx";

const DEFAULT_PRESETS = ["all", "30d", "7d", "custom"];

export function DateRangePicker({ value, onChange, presets = DEFAULT_PRESETS }) {
  const [mode, setMode] = useState(() => detectMode(value, presets));
  const [customOpen, setCustomOpen] = useState(false);
  const [customSince, setCustomSince] = useState(() => isoToInput(value.since));
  const [customUntil, setCustomUntil] = useState(() => isoToInput(value.until));
  const rootRef = useRef(null);

  useEffect(() => {
    setMode(detectMode(value, presets));
    setCustomSince(isoToInput(value.since));
    setCustomUntil(isoToInput(value.until));
  }, [value.since, value.until, presets]);

  // Click outside closes the custom popover (but not the calendar inside it —
  // DateField has its own outside-click handler).
  useEffect(() => {
    if (!customOpen) return;
    const onDoc = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) {
        setCustomOpen(false);
      }
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [customOpen]);

  const pick = (m) => {
    if (m === "custom") {
      setMode("custom");
      setCustomOpen((o) => !o);
      return;
    }
    setMode(m);
    setCustomOpen(false);
    if (m === "all") onChange({ since: null, until: null });
    else if (m === "30d") onChange({ since: daysAgoIso(30), until: null });
    else if (m === "7d") onChange({ since: daysAgoIso(7), until: null });
  };

  const applyCustom = () => {
    onChange({
      since: customSince ? new Date(customSince).toISOString() : null,
      until: customUntil ? new Date(customUntil).toISOString() : null,
    });
    setCustomOpen(false);
  };

  return (
    <div ref={rootRef} style={{ position: "relative", display: "inline-block" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
        {presets.includes("all") && (
          <FilterPill active={mode === "all"} onClick={() => pick("all")}>all time</FilterPill>
        )}
        {presets.includes("30d") && (
          <FilterPill active={mode === "30d"} onClick={() => pick("30d")}>30 days</FilterPill>
        )}
        {presets.includes("7d") && (
          <FilterPill active={mode === "7d"} onClick={() => pick("7d")}>7 days</FilterPill>
        )}
        {presets.includes("custom") && (
          <FilterPill active={mode === "custom"} onClick={() => pick("custom")}>
            {mode === "custom" ? formatRangeLabel(value) : "custom"}
          </FilterPill>
        )}
      </div>

      {mode === "custom" && customOpen && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 8px)",
            right: 0,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 14,
            zIndex: 25,
            minWidth: 380,
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 10,
          }}
        >
          <DateField
            label="from"
            value={customSince}
            onChange={setCustomSince}
            max={customUntil || todayInput()}
            placeholder="any"
          />
          <DateField
            label="to"
            value={customUntil}
            onChange={setCustomUntil}
            min={customSince}
            max={todayInput()}
            placeholder="now"
          />
          <div
            style={{
              gridColumn: "1 / -1",
              display: "flex",
              justifyContent: "flex-end",
              gap: 8,
              marginTop: 4,
              paddingTop: 10,
              borderTop: "1px solid var(--border)",
            }}
          >
            <button
              type="button"
              onClick={() => {
                setCustomSince("");
                setCustomUntil("");
              }}
              style={{
                padding: "7px 12px",
                fontSize: 12,
                fontFamily: "var(--font-sans)",
                background: "transparent",
                color: "var(--fg-3)",
                border: "none",
                cursor: "pointer",
              }}
            >
              clear
            </button>
            <button
              type="button"
              onClick={applyCustom}
              disabled={!customSince && !customUntil}
              style={{
                padding: "7px 14px",
                fontSize: 13,
                fontFamily: "var(--font-sans)",
                fontWeight: 500,
                background: "var(--accent)",
                color: "var(--on-accent)",
                border: "1px solid var(--accent)",
                borderRadius: "var(--radius-md)",
                cursor: !customSince && !customUntil ? "not-allowed" : "pointer",
                opacity: !customSince && !customUntil ? 0.5 : 1,
              }}
            >
              apply
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const SHORT_MONTHS = [
  "jan", "feb", "mar", "apr", "may", "jun",
  "jul", "aug", "sep", "oct", "nov", "dec",
];

function formatShort(d, withYear) {
  const s = `${SHORT_MONTHS[d.getMonth()]} ${d.getDate()}`;
  return withYear ? `${s}, ${d.getFullYear()}` : s;
}

// Pill label when the picker is in custom mode. Surfaces the chosen bounds
// so the user can tell what range is active without reopening the popover.
function formatRangeLabel({ since, until }) {
  if (!since && !until) return "custom";
  const sinceD = since ? new Date(since) : null;
  const untilD = until ? new Date(until) : null;
  if (sinceD && untilD) {
    const sameYear = sinceD.getFullYear() === untilD.getFullYear();
    return `${formatShort(sinceD, !sameYear)} – ${formatShort(untilD, true)}`;
  }
  if (sinceD) return `since ${formatShort(sinceD, true)}`;
  return `until ${formatShort(untilD, true)}`;
}

function isoToInput(iso) {
  if (!iso) return "";
  return new Date(iso).toISOString().slice(0, 10);
}

function todayInput() {
  return new Date().toISOString().slice(0, 10);
}

function daysAgoIso(d) {
  return new Date(Date.now() - d * 24 * 3600 * 1000).toISOString();
}

function detectMode({ since, until }, presets = DEFAULT_PRESETS) {
  if (!since && !until) return "all";
  if (since && !until) {
    const ageDays = (Date.now() - new Date(since).getTime()) / (24 * 3600 * 1000);
    if (presets.includes("30d") && Math.abs(ageDays - 30) < 1) return "30d";
    if (presets.includes("7d") && Math.abs(ageDays - 7) < 1) return "7d";
  }
  return "custom";
}
