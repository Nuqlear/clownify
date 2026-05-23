// Fallback card for feed item types this bundle doesn't know about.
//
// Renders a single-line placeholder so a backend rollout that introduces
// a new item type (e.g. ai_analysis) doesn't blank the feed for clients
// on the older frontend. The user sees "new card type — refresh to
// see it" rather than a broken page.

import { Card } from "../ui/Card.jsx";

export function UnknownItemCard({ item }) {
  return (
    <Card>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          color: "var(--fg-3)",
          padding: "8px 4px",
        }}
      >
        unknown feed item type: <code>{item.type}</code> — refresh to update.
      </div>
    </Card>
  );
}
