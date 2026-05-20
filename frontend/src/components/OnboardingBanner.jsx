// Sticky CTA banner shown when an authenticated friend hasn't shared their
// auth + share codes yet. Without this, a freshly-added friend signs in and
// has no obvious next step — the feed is empty because nothing's polling for
// them yet.
//
// Hidden on /onboarding itself (the CTA target) and /login (no shell).

import { Link, useLocation } from "react-router-dom";
import { Icon } from "./ui/Icon.jsx";
import { useCurrentUser } from "../api/queries.js";

export function OnboardingBanner() {
  const me = useCurrentUser();
  const location = useLocation();
  const u = me.data;
  if (!u) return null;
  if (!u.is_friend) return null;
  if (u.is_onboarded) return null;
  if (location.pathname.startsWith("/onboarding") || location.pathname.startsWith("/login")) {
    return null;
  }

  return (
    <Link
      to="/onboarding"
      style={{
        display: "flex",
        alignItems: "center",
        gap: 12,
        padding: "10px 24px",
        background: "color-mix(in oklab, var(--accent) 14%, var(--surface-1))",
        borderBottom: "1px solid color-mix(in oklab, var(--accent) 40%, var(--border))",
        color: "var(--fg-0)",
        textDecoration: "none",
        borderTop: "none",
      }}
      onMouseEnter={(e) =>
        (e.currentTarget.style.background = "color-mix(in oklab, var(--accent) 22%, var(--surface-1))")
      }
      onMouseLeave={(e) =>
        (e.currentTarget.style.background = "color-mix(in oklab, var(--accent) 14%, var(--surface-1))")
      }
    >
      <Icon name="info" size={16} style={{ color: "var(--accent)", flexShrink: 0 }} />
      <span style={{ fontSize: 13 }}>
        you haven't shared your premier auth + share code yet — clownify can't
        pull your matches until you do.
      </span>
      <span
        style={{
          marginLeft: "auto",
          display: "inline-flex",
          alignItems: "center",
          gap: 4,
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          color: "var(--accent)",
          textTransform: "uppercase",
          letterSpacing: "0.06em",
          whiteSpace: "nowrap",
        }}
      >
        set them up
        <Icon name="chevronR" size={12} />
      </span>
    </Link>
  );
}
