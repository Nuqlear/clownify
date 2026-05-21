// Surfaces auth errors that the backend redirects to after a failed Steam
// OpenID flow. The /api/auth/steam/callback handler bounces to
// `/?error=<code>&steam_id=<id>`; this banner reads those params and shows a
// friendly message. Dismissing strips the params from the URL.
//
// Error codes:
//   not_allowed     — verified SteamID isn't on the friend allow-list. The
//                     SteamID is surfaced so the user can ask the admin to
//                     add it.
//   openid_invalid  — Steam's OpenID response failed signature verification.

import { useSearchParams } from "react-router-dom";
import { Icon } from "./ui/Icon.jsx";

const MESSAGES = {
  not_allowed:
    "your steam account isn't on the allow-list yet. ask the admin to add you.",
  openid_invalid:
    "steam sign-in failed. the openid response didn't verify. try again.",
};

export function AuthErrorBanner() {
  const [search, setSearch] = useSearchParams();
  const error = search.get("error");
  if (!error || !(error in MESSAGES)) return null;
  const steamId = search.get("steam_id");

  const dismiss = () => {
    const next = new URLSearchParams(search);
    next.delete("error");
    next.delete("steam_id");
    setSearch(next, { replace: true });
  };

  return (
    <div
      role="alert"
      style={{
        display: "flex",
        alignItems: "center",
        gap: 12,
        padding: "10px 24px",
        background: "var(--negative-bg)",
        borderBottom: "1px solid color-mix(in oklab, var(--negative) 40%, var(--border))",
        color: "var(--negative)",
        fontFamily: "var(--font-mono)",
        fontSize: 12,
      }}
    >
      <Icon name="info" size={16} style={{ flexShrink: 0 }} />
      <span style={{ color: "var(--fg-1)" }}>{MESSAGES[error]}</span>
      {error === "not_allowed" && steamId && (
        <span style={{ color: "var(--fg-3)" }}>· your steamid: {steamId}</span>
      )}
      <button
        type="button"
        onClick={dismiss}
        title="dismiss"
        aria-label="dismiss"
        style={{
          marginLeft: "auto",
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          width: 22,
          height: 22,
          background: "transparent",
          color: "var(--fg-3)",
          border: "none",
          borderRadius: "var(--radius-sm)",
          cursor: "pointer",
          fontSize: 16,
          lineHeight: 1,
        }}
      >
        ×
      </button>
    </div>
  );
}
