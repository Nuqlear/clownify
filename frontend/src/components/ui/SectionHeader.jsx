export function SectionHeader({ title, sub, action, style }) {
  return (
    <div
      style={{
        display: "flex",
        alignItems: "flex-end",
        justifyContent: "space-between",
        gap: 16,
        flexWrap: "wrap",
        marginBottom: 12,
        ...style,
      }}
    >
      <div>
        {sub && (
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 11,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
              marginBottom: 6,
            }}
          >
            {sub}
          </div>
        )}
        <h1
          style={{
            fontSize: 32,
            fontWeight: 600,
            color: "var(--fg-0)",
            letterSpacing: "-0.02em",
            margin: 0,
          }}
        >
          {title}
        </h1>
      </div>
      {action}
    </div>
  );
}

export function FilterPill({ active, onClick, children }) {
  return (
    <button
      onClick={onClick}
      type="button"
      style={{
        padding: "5px 12px",
        borderRadius: "var(--radius-pill)",
        border: "1px solid " + (active ? "var(--accent)" : "var(--border)"),
        background: active ? "var(--accent)" : "transparent",
        color: active ? "var(--on-accent)" : "var(--fg-2)",
        fontFamily: "var(--font-sans)",
        fontSize: 12,
        fontWeight: 500,
        cursor: "pointer",
        transition: "all var(--dur-fast) var(--ease-out)",
      }}
    >
      {children}
    </button>
  );
}
