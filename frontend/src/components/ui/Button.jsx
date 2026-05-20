import { useState } from "react";

const BASE = {
  fontFamily: "var(--font-sans)",
  fontWeight: 500,
  borderRadius: "var(--radius-md)",
  border: "1px solid transparent",
  transition: "all var(--dur-fast) var(--ease-out)",
  lineHeight: 1.2,
  display: "inline-flex",
  alignItems: "center",
  gap: 8,
};

const SIZES = {
  sm: { padding: "5px 10px", fontSize: 12, borderRadius: "var(--radius-sm)" },
  md: { padding: "8px 14px", fontSize: 14 },
};

const VARIANTS = {
  primary:   { background: "var(--accent)",   color: "var(--on-accent)" },
  secondary: { background: "var(--surface-1)", color: "var(--fg-1)", borderColor: "var(--border)" },
  ghost:     { background: "transparent",     color: "var(--fg-1)" },
  danger:    { background: "transparent",     color: "var(--negative)", borderColor: "var(--border)" },
};

const HOVER_BG = {
  primary:   "var(--accent-hover)",
  secondary: "var(--surface-2)",
  ghost:     "var(--surface-2)",
  danger:    "var(--negative-bg)",
};

export function Button({
  variant = "secondary",
  size = "md",
  children,
  onClick,
  style,
  type,
  disabled,
  title,
  as: As = "button",
  ...rest
}) {
  const [hover, setHover] = useState(false);
  const merged = {
    ...BASE,
    ...SIZES[size],
    ...VARIANTS[variant],
    ...(hover && !disabled ? { background: HOVER_BG[variant] } : {}),
    cursor: disabled ? "not-allowed" : "pointer",
    opacity: disabled ? 0.5 : 1,
    ...style,
  };
  return (
    <As
      type={As === "button" ? type || "button" : undefined}
      onClick={onClick}
      disabled={As === "button" ? disabled : undefined}
      title={title}
      style={merged}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      {...rest}
    >
      {children}
    </As>
  );
}
