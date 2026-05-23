// Facade over the existing `MatchCard` for the polymorphic feed registry.
//
// The premier card's render logic (friend rows, highlight footer, score
// chip) is unchanged — we just adapt the new envelope shape
// `{id, type, occurred_at, payload}` to the legacy `card` prop. The
// per-friend stats, highlights, and final scores all live under
// `item.payload` now.

import { MatchCard } from "../MatchCard.jsx";

export function PremierMatchCard({ item }) {
  // payload is exactly the legacy FeedCard shape — MatchCard renders it
  // unmodified.
  return <MatchCard card={item.payload} />;
}
