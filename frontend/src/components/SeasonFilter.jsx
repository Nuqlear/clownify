// Global season selector. Mounted in the topbar next to the match-type
// pill row. Visible only when the active scope can include inhouse data
// (match_type is 'all' or 'inhouse') — there's no concept of a Premier
// "season" so we hide the control for match_type='premier'.
//
// Trigger button + popover, matching the PlayerMultiSelect / RoundFilter
// pattern used elsewhere. The active season is marked with a small green
// dot rather than a verbose "active" label so the trigger text and each
// row read cleanly.

import { useEffect, useRef, useState } from "react";
import { useMatchTypeFilter } from "../hooks/useMatchTypeFilter.js";
import { useSeasonFilter } from "../hooks/useSeasonFilter.js";
import { Icon } from "./ui/Icon.jsx";

function fmtIsoDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toISOString().slice(0, 10);
  } catch {
    return "";
  }
}

export function SeasonFilter() {
  const [source] = useMatchTypeFilter();
  const [seasonId, setSeasonId, { seasons, isLoading }] = useSeasonFilter();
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

  if (source === "premier") return null;
  if (isLoading || seasons.length === 0) return null;

  const selected = seasons.find((s) => s.id === seasonId) ?? null;
  // "inhouse" prefix on the trigger so it can't be misread as Premier
  // season chrome when the dropdown is closed and there's no popover
  // header to anchor it.
  const triggerLabel = selected
    ? `inhouse · season ${selected.id}`
    : "inhouse · all seasons";

  const choose = (id) => {
    setSeasonId(id);
    setOpen(false);
  };

  return (
    <div ref={rootRef} style={{ position: "relative" }}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 8,
          padding: "5px 10px",
          background: open ? "var(--surface-2)" : "var(--surface-1)",
          border: "1px solid " + (open ? "var(--border-strong)" : "var(--border)"),
          borderRadius: "var(--radius-md)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          cursor: "pointer",
          transition: "all var(--dur-fast) var(--ease-out)",
        }}
      >
        <Icon name="calendar" size={12} style={{ color: "var(--fg-3)" }} />
        <span>{triggerLabel}</span>
        <Icon name="chevronD" size={11} style={{ color: "var(--fg-3)" }} />
      </button>

      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            left: 0,
            minWidth: 240,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 4,
            zIndex: 20,
          }}
        >
          <div
            style={{
              padding: "6px 10px 8px",
              fontFamily: "var(--font-mono)",
              fontSize: 10,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
              borderBottom: "1px solid var(--border)",
              marginBottom: 4,
            }}
          >
            inhouse seasons
          </div>
          <SeasonRow
            label="all seasons"
            sublabel="every inhouse match across history"
            checked={seasonId == null}
            onClick={() => choose(null)}
          />
          <div style={{ height: 1, background: "var(--border)", margin: "4px 0" }} />
          {seasons.map((s) => (
            <SeasonRow
              key={s.id}
              label={`season ${s.id}`}
              sublabel={`started ${fmtIsoDate(s.started_at)}`}
              isActive={s.is_active}
              checked={seasonId === s.id}
              onClick={() => choose(s.id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function SeasonRow({ label, sublabel, isActive = false, checked, onClick }) {
  const [hover, setHover] = useState(false);
  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: "grid",
        gridTemplateColumns: "12px 1fr auto",
        gap: 10,
        alignItems: "center",
        width: "100%",
        padding: "8px 10px",
        background: hover || checked ? "var(--surface-2)" : "transparent",
        border: "none",
        borderRadius: "var(--radius-sm)",
        color: "var(--fg-1)",
        cursor: "pointer",
        textAlign: "left",
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
    >
      <span
        aria-hidden
        style={{
          display: "inline-block",
          width: 6,
          height: 6,
          borderRadius: 999,
          background: checked ? "var(--accent)" : "transparent",
          border: checked ? "none" : "1px solid var(--border-strong)",
        }}
      />
      <div style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
        <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-1)" }}>
          {label}
        </span>
        {sublabel && (
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)" }}>
            {sublabel}
          </span>
        )}
      </div>
      {isActive && (
        <span
          title="active season — new lobbies write rating to this season"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 5,
            fontFamily: "var(--font-mono)",
            fontSize: 10,
            color: "var(--positive)",
          }}
        >
          <span
            style={{
              width: 6,
              height: 6,
              borderRadius: 999,
              background: "var(--positive)",
              boxShadow: "0 0 0 3px color-mix(in oklab, var(--positive) 25%, transparent)",
            }}
          />
          live
        </span>
      )}
    </button>
  );
}
