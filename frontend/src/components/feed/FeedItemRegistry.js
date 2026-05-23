// Polymorphic feed registry (design D12).
//
// The feed page dispatches each typed item through this registry:
//
//   const Card = REGISTRY[item.type] ?? UnknownItemCard;
//   <Card item={item} key={item.id} />
//
// Adding a new feed item type = one entry here + a new card component.
// Unknown types render a generic placeholder so a backend rollout that
// adds a new type doesn't blank the feed for clients on an older bundle.

import { PremierMatchCard } from "./PremierMatchCard.jsx";
import { InhouseMatchCard } from "./InhouseMatchCard.jsx";
import { UnknownItemCard } from "./UnknownItemCard.jsx";

export const FEED_ITEM_REGISTRY = {
  premier_match: PremierMatchCard,
  inhouse_match: InhouseMatchCard,
};

export function resolveFeedCard(type) {
  return FEED_ITEM_REGISTRY[type] ?? UnknownItemCard;
}

export { UnknownItemCard };
