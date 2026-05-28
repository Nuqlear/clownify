// The currency mark — the same `economy` glyph the topbar uses, so balances
// and prices look identical everywhere. Inline-aligned with surrounding text.

import { Icon } from "./Icon.jsx";

export function Coin({ size = 12, style }) {
  return <Icon name="economy" size={size} style={{ verticalAlign: "-0.12em", ...style }} />;
}
