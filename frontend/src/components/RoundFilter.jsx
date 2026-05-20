// Round multi-select — trigger button + popover with a vertical checkbox
// list (one row per round, matching the player-filter chrome).
//
// `rounds` is the match's round list (RoundRead schema); `selected` is an
// array of round numbers; empty array = "all rounds".

import { useEffect, useRef, useState } from "react";
import { Icon } from "./ui/Icon.jsx";
import { sideSwitchRounds } from "../lib/teams.js";

export function RoundFilter({ rounds, selected, onChange, align = "left" }) {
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

  const sel = selected ?? [];
  const allRounds = rounds ?? [];

  const toggle = (n) =>
    onChange(sel.includes(n) ? sel.filter((x) => x !== n) : [...sel, n]);

  const triggerLabel = sel.length === 0
    ? "all rounds"
    : sel.length === 1
      ? `R${sel[0]}`
      : sel.length <= 3
        ? sel.map((n) => `R${n}`).join(", ")
        : `${sel.length} rounds`;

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
          background: open || sel.length ? "var(--surface-2)" : "var(--surface-1)",
          border: "1px solid " + (open ? "var(--border-strong)" : "var(--border)"),
          borderRadius: "var(--radius-md)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-sans)",
          fontSize: 13,
          cursor: "pointer",
        }}
      >
        <Icon name="calendar" size={14} style={{ color: "var(--fg-2)" }} />
        <span style={{ color: sel.length ? "var(--fg-1)" : "var(--fg-2)" }}>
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
            width: 220,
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
            <span>{allRounds.length} rounds</span>
            {sel.length > 0 && (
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

          <div style={{ maxHeight: 320, overflowY: "auto" }}>
            {(() => {
              const swapAt = new Set(sideSwitchRounds(allRounds));
              const out = [];
              allRounds.forEach((r, idx) => {
                if (idx > 0 && swapAt.has(r.round_number)) {
                  out.push(<HalfDivider key={`d${r.round_number}`} round={r.round_number} />);
                }
                out.push(
                  <RoundRow
                    key={r.round_number}
                    round={r}
                    checked={sel.includes(r.round_number)}
                    onClick={() => toggle(r.round_number)}
                  />,
                );
              });
              return out;
            })()}
          </div>
        </div>
      )}
    </div>
  );
}

function HalfDivider({ round }) {
  const label = round === 13
    ? "halftime · sides swap"
    : round === 25
      ? "overtime · sides swap"
      : "OT half · sides swap";
  return (
    <div
      style={{
        padding: "6px 8px 4px",
        margin: "4px 0 2px",
        borderTop: "1px dashed var(--border)",
        fontFamily: "var(--font-mono)",
        fontSize: 9,
        color: "var(--accent)",
        textTransform: "uppercase",
        letterSpacing: "0.1em",
        textAlign: "center",
      }}
    >
      {label}
    </div>
  );
}

function RoundRow({ round, checked, onClick }) {
  const [hover, setHover] = useState(false);
  const sideColor = round.winner_side === "T" ? "var(--orange-400)"
    : round.winner_side === "CT" ? "var(--info)"
    : "var(--fg-3)";
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: "grid",
        gridTemplateColumns: "16px 36px 1fr",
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
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 12,
          color: "var(--fg-1)",
        }}
      >
        R{round.round_number}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: sideColor,
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {round.winner_side ?? "—"} {round.win_type ? `· ${round.win_type}` : ""}
      </span>
    </div>
  );
}
