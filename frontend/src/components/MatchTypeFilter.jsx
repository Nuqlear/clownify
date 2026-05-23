// Global match-type pill row. Mounts once in the layout topbar so it
// appears on every authenticated route. Three pills — All / Premier /
// Inhouse — driving the `useMatchTypeFilter` hook which propagates to
// every list query in the app.

import { useMatchTypeFilter } from "../hooks/useMatchTypeFilter.js";

const PILLS = [
  { value: "all", label: "all" },
  { value: "premier", label: "premier" },
  { value: "inhouse", label: "inhouse" },
];

export function MatchTypeFilter() {
  const [source, setSource] = useMatchTypeFilter();

  return (
    <div
      role="tablist"
      aria-label="match type"
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 4,
        padding: 2,
        background: "var(--surface-1)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-md)",
      }}
    >
      {PILLS.map((p) => {
        const active = source === p.value;
        return (
          <button
            key={p.value}
            role="tab"
            aria-selected={active}
            type="button"
            onClick={() => setSource(p.value)}
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              textTransform: "lowercase",
              padding: "5px 10px",
              border: "none",
              borderRadius: "var(--radius-sm)",
              background: active ? "var(--surface-3)" : "transparent",
              color: active ? "var(--fg-1)" : "var(--fg-3)",
              cursor: "pointer",
              transition: "background var(--dur-fast) var(--ease-out)",
            }}
          >
            {p.label}
          </button>
        );
      })}
    </div>
  );
}
