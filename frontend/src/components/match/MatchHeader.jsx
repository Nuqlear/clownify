// Source-aware match-detail header shell (design D13).
//
// Dispatches on `match.source` ("premier" | "inhouse"). Falls back to the
// Premier header for unknown sources so a backend upgrade that introduces
// a new source doesn't blank the detail page on older bundles.

import { PremierMatchHeader } from "./PremierMatchHeader.jsx";
import { InhouseMatchHeader } from "./InhouseMatchHeader.jsx";

export function MatchHeader({ match, friendsInMatch }) {
  if (match.source === "inhouse") {
    return <InhouseMatchHeader match={match} />;
  }
  return <PremierMatchHeader match={match} friendsInMatch={friendsInMatch} />;
}
