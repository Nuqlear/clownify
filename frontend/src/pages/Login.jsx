// Login — centered single-column "sign in with steam" surface. Rendered bare
// (no sidebar/topbar — see AppShell / LoginShell in App.jsx).
//
// Reads ?error= and shows a hint. If the user is already signed in we bounce
// them to /.

import { useEffect } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useCurrentUser } from "../api/queries.js";
import { Chip } from "../components/ui/Chip.jsx";

const ERROR_MESSAGES = {
  not_allowed:
    "your steam account isn't on the allow-list yet. ask the admin to add you.",
  openid_invalid:
    "steam sign-in failed. the openid response didn't verify. try again.",
};

export function Login() {
  const me = useCurrentUser();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const error = search.get("error");
  const steamId = search.get("steam_id");

  useEffect(() => {
    if (me.data) navigate("/", { replace: true });
  }, [me.data, navigate]);

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        padding: 40,
      }}
    >
      <div
        style={{
          width: 420,
          display: "flex",
          flexDirection: "column",
          gap: 24,
          alignItems: "center",
          textAlign: "center",
        }}
      >
        <span
          aria-hidden="true"
          style={{ fontSize: 56, lineHeight: 1, display: "inline-block" }}
        >
          🤡
        </span>

        <div>
          <h1
            style={{
              fontSize: 32,
              fontWeight: 600,
              color: "var(--fg-0)",
              letterSpacing: "-0.02em",
              margin: 0,
            }}
          >
            sign in to clownify
          </h1>
          <p
            style={{
              fontSize: 14,
              color: "var(--fg-2)",
              marginTop: 8,
              lineHeight: 1.5,
            }}
          >
            reads are public — feed, matches, profiles, leaderboard. you only
            need this to edit your own codes or run admin actions.
          </p>
        </div>

        {error && (
          <div
            style={{
              width: "100%",
              padding: "12px 14px",
              borderRadius: "var(--radius-md)",
              background: "var(--negative-bg)",
              color: "var(--negative)",
              fontFamily: "var(--font-mono)",
              fontSize: 12,
              textAlign: "left",
            }}
          >
            {ERROR_MESSAGES[error] ?? error}
            {error === "not_allowed" && steamId && (
              <div style={{ marginTop: 6, color: "var(--fg-3)" }}>
                your steamid: {steamId}
              </div>
            )}
          </div>
        )}

        <a
          href="/api/auth/steam/login"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 10,
            background: "#1B2838",
            color: "#FFFFFF",
            border: "1px solid #2C3E50",
            borderRadius: "var(--radius-md)",
            padding: "12px 22px",
            fontFamily: "var(--font-sans)",
            fontSize: 14,
            fontWeight: 500,
            textDecoration: "none",
            borderBottom: "1px solid #2C3E50",
            transition: "all var(--dur-fast) var(--ease-out)",
          }}
          onMouseEnter={(e) => (e.currentTarget.style.background = "#243B53")}
          onMouseLeave={(e) => (e.currentTarget.style.background = "#1B2838")}
        >
          <SteamGlyph />
          sign in with steam
        </a>

        <div
          style={{
            background: "var(--surface-1)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-md)",
            padding: "14px 16px",
            textAlign: "left",
            width: "100%",
          }}
        >
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 10,
              color: "var(--fg-3)",
              textTransform: "uppercase",
              letterSpacing: "0.08em",
              marginBottom: 8,
            }}
          >
            access policy
          </div>
          <ul
            style={{
              margin: 0,
              padding: 0,
              listStyle: "none",
              display: "flex",
              flexDirection: "column",
              gap: 6,
            }}
          >
            <Bullet>
              you must be on the admin's{" "}
              <span style={{ color: "var(--fg-1)" }}>steamid allow-list</span>
            </Bullet>
            <Bullet>
              only your steamid is shared — no email, no friends list, no game
              library
            </Bullet>
            <Bullet>session cookie is opaque + server-revocable. log out anytime.</Bullet>
          </ul>
        </div>

        <div
          style={{
            display: "flex",
            gap: 12,
            alignItems: "center",
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
          }}
        >
          <span>not on the list? bug the admin in discord.</span>
          <span style={{ color: "var(--border-strong)" }}>·</span>
          <Link to="/" style={{ color: "var(--fg-3)" }}>
            keep browsing
          </Link>
        </div>
      </div>
    </div>
  );
}

function Bullet({ children }) {
  return (
    <li
      style={{
        display: "flex",
        gap: 10,
        alignItems: "flex-start",
        fontSize: 12,
        color: "var(--fg-2)",
      }}
    >
      <span
        style={{
          width: 4,
          height: 4,
          borderRadius: 999,
          background: "var(--accent)",
          marginTop: 7,
          flexShrink: 0,
        }}
      />
      <span>{children}</span>
    </li>
  );
}

function SteamGlyph() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M12 .5C5.65.5.5 5.65.5 12c0 5.16 3.42 9.55 8.12 11.04l-.13-.04 3.42-1.16a2.5 2.5 0 0 0 1.46-1.42c.27-.62.27-1.36 0-1.98a2.6 2.6 0 0 0-.16-.32l6.86-4.92a3.84 3.84 0 1 0-3.84-6.6L12.4 10.1c-.16 0-.32.02-.48.05L7.83 8.4a2.43 2.43 0 1 0-2.06 4.4l3.56 1.46a2.5 2.5 0 0 0 4.34 1.66l3.43-1.16c.16-.05.31-.12.46-.2A3.84 3.84 0 0 1 12 23.5C5.65 23.5.5 18.35.5 12S5.65.5 12 .5z" />
    </svg>
  );
}
