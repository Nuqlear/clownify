// Minimal calendar-popover date field.
//
// Replaces the native <input type="date"> because Chrome's day picker is a
// tiny icon button + locale-dependent text format that doesn't read well
// inside a dark-mode panel. This component keeps full control: a trigger
// button shows the current date, clicking opens a month grid, picking a day
// fires onChange with a YYYY-MM-DD string.
//
// No external date library — everything is plain `Date` arithmetic.

import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon.jsx";

const WEEK = ["mo", "tu", "we", "th", "fr", "sa", "su"];
const MONTHS = [
  "january", "february", "march", "april", "may", "june",
  "july", "august", "september", "october", "november", "december",
];

export function DateField({
  label,
  value,
  onChange,
  min,
  max,
  placeholder = "any",
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);
  const buttonRef = useRef(null);

  // Anchor the visible month on the current selection (or "now" when empty).
  const [view, setView] = useState(() =>
    monthStart(parseYmd(value) ?? parseYmd(max) ?? new Date()),
  );
  useEffect(() => {
    if (value) setView(monthStart(parseYmd(value)));
  }, [value]);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false);
    };
    const onKey = (e) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const selected = parseYmd(value);
  const lo = parseYmd(min);
  const hi = parseYmd(max);
  const today = startOfDay(new Date());

  const cells = buildMonthCells(view);

  const pick = (d) => {
    onChange(toYmd(d));
    setOpen(false);
    buttonRef.current?.focus();
  };

  const clear = () => {
    onChange("");
    setOpen(false);
  };

  const inRange = (d) => {
    if (lo && d < lo) return false;
    if (hi && d > hi) return false;
    return true;
  };

  return (
    <div
      ref={rootRef}
      style={{ position: "relative", display: "flex", flexDirection: "column", gap: 4 }}
    >
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {label}
      </span>
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen((o) => !o)}
        style={{
          display: "flex",
          alignItems: "center",
          gap: 8,
          background: "var(--surface-1)",
          border: "1px solid " + (open ? "var(--accent)" : "var(--border)"),
          borderRadius: "var(--radius-xs)",
          color: selected ? "var(--fg-1)" : "var(--fg-3)",
          fontFamily: "var(--font-mono)",
          fontSize: 13,
          padding: "8px 10px",
          cursor: "pointer",
          textAlign: "left",
          transition: "border-color var(--dur-fast) var(--ease-out)",
        }}
      >
        <Icon name="calendar" size={13} style={{ color: "var(--fg-3)" }} />
        <span style={{ flex: 1 }}>{selected ? formatDisplay(selected) : placeholder}</span>
        {selected && (
          <span
            onClick={(e) => {
              e.stopPropagation();
              clear();
            }}
            title="clear"
            style={{
              color: "var(--fg-3)",
              fontSize: 14,
              cursor: "pointer",
              padding: "0 2px",
              lineHeight: 1,
            }}
          >
            ×
          </span>
        )}
      </button>

      {open && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            left: 0,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 12,
            zIndex: 30,
            width: 252,
          }}
        >
          <Header
            view={view}
            onPrev={() => setView((v) => addMonths(v, -1))}
            onNext={() => setView((v) => addMonths(v, 1))}
          />
          <Grid
            cells={cells}
            view={view}
            selected={selected}
            today={today}
            inRange={inRange}
            onPick={pick}
          />
          <Footer onToday={() => pick(today)} />
        </div>
      )}
    </div>
  );
}

function Header({ view, onPrev, onNext }) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        marginBottom: 8,
      }}
    >
      <NavBtn onClick={onPrev} dir="prev" />
      <span
        style={{
          fontFamily: "var(--font-sans)",
          fontSize: 13,
          fontWeight: 500,
          color: "var(--fg-1)",
        }}
      >
        {MONTHS[view.getMonth()]} {view.getFullYear()}
      </span>
      <NavBtn onClick={onNext} dir="next" />
    </div>
  );
}

function NavBtn({ onClick, dir }) {
  return (
    <button
      type="button"
      onClick={onClick}
      style={{
        width: 24,
        height: 24,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        background: "transparent",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-sm)",
        color: "var(--fg-2)",
        cursor: "pointer",
      }}
    >
      <Icon name={dir === "prev" ? "chevronL" : "chevronR"} size={12} />
    </button>
  );
}

function Grid({ cells, view, selected, today, inRange, onPick }) {
  return (
    <>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(7, 1fr)",
          gap: 2,
          marginBottom: 4,
        }}
      >
        {WEEK.map((d) => (
          <div
            key={d}
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 10,
              textTransform: "uppercase",
              color: "var(--fg-3)",
              textAlign: "center",
              padding: "4px 0",
              letterSpacing: "0.04em",
            }}
          >
            {d}
          </div>
        ))}
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(7, 1fr)",
          gap: 2,
        }}
      >
        {cells.map((d, i) => (
          <DayCell
            key={i}
            date={d}
            view={view}
            selected={selected}
            today={today}
            inRange={inRange}
            onPick={onPick}
          />
        ))}
      </div>
    </>
  );
}

function DayCell({ date, view, selected, today, inRange, onPick }) {
  const isOther = date.getMonth() !== view.getMonth();
  const isSelected = selected && sameDay(selected, date);
  const isToday = sameDay(today, date);
  const allowed = inRange(date);

  let bg = "transparent";
  let color = "var(--fg-1)";
  let border = "1px solid transparent";
  if (isSelected) {
    bg = "var(--accent)";
    color = "var(--on-accent)";
  } else if (isToday) {
    border = "1px solid var(--accent)";
  } else if (isOther) {
    color = "var(--fg-muted)";
  }

  return (
    <button
      type="button"
      disabled={!allowed}
      onClick={() => onPick(date)}
      style={{
        height: 30,
        background: bg,
        border,
        borderRadius: "var(--radius-sm)",
        color,
        fontFamily: "var(--font-mono)",
        fontVariantNumeric: "tabular-nums",
        fontSize: 12,
        cursor: allowed ? "pointer" : "not-allowed",
        opacity: allowed ? 1 : 0.35,
        padding: 0,
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
      onMouseEnter={(e) => {
        if (!isSelected && allowed) e.currentTarget.style.background = "var(--surface-2)";
      }}
      onMouseLeave={(e) => {
        if (!isSelected) e.currentTarget.style.background = "transparent";
      }}
    >
      {date.getDate()}
    </button>
  );
}

function Footer({ onToday }) {
  return (
    <div
      style={{
        display: "flex",
        justifyContent: "flex-end",
        marginTop: 8,
        paddingTop: 8,
        borderTop: "1px solid var(--border)",
      }}
    >
      <button
        type="button"
        onClick={onToday}
        style={{
          background: "transparent",
          border: "none",
          color: "var(--fg-3)",
          fontFamily: "var(--font-mono)",
          fontSize: 11,
          textTransform: "uppercase",
          letterSpacing: "0.06em",
          cursor: "pointer",
          padding: "2px 4px",
        }}
      >
        today
      </button>
    </div>
  );
}

// ─────────────────────────── date helpers ───────────────────────────

function parseYmd(s) {
  if (!s) return null;
  // Accept either "YYYY-MM-DD" or an ISO string with time.
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
  if (!m) return null;
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
}

function toYmd(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function startOfDay(d) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

function monthStart(d) {
  return new Date(d.getFullYear(), d.getMonth(), 1);
}

function addMonths(d, n) {
  return new Date(d.getFullYear(), d.getMonth() + n, 1);
}

function sameDay(a, b) {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

function formatDisplay(d) {
  // "may 19, 2026" — terminal-y, no locale guesswork.
  return `${MONTHS[d.getMonth()].slice(0, 3)} ${d.getDate()}, ${d.getFullYear()}`;
}

// Build a 6×7 = 42-cell grid starting on the Monday on or before the first of
// the month. Always 6 rows for layout stability.
function buildMonthCells(view) {
  const first = monthStart(view);
  const dow = (first.getDay() + 6) % 7; // 0 = Mon
  const start = new Date(first);
  start.setDate(first.getDate() - dow);
  const out = [];
  for (let i = 0; i < 42; i++) {
    const d = new Date(start);
    d.setDate(start.getDate() + i);
    out.push(d);
  }
  return out;
}
