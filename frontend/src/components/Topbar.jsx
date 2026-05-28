// Sticky topbar.
//
// Crumbs derive from useLocation().pathname — we use the classic
// <BrowserRouter>, not the data router, so the `useMatches` API isn't
// available here. The path-to-crumbs map lives in `crumbsForPath`.
//
// Identity lives only here (not in the sidebar). The admin link surfaces
// only for admin users; the user chip links to /me. Anonymous users see
// a "sign in" button instead.

import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Icon } from "./ui/Icon.jsx";
import { Avatar } from "./ui/Avatar.jsx";
import { Button } from "./ui/Button.jsx";
import { MatchTypeFilter } from "./MatchTypeFilter.jsx";
import { SeasonFilter } from "./SeasonFilter.jsx";
import { useBalance, useCurrentUser, useLogout, usePlayers } from "../api/queries.js";
import { aliasTag, displayName, fmtCoins } from "../lib/format.js";

export function Topbar() {
  const location = useLocation();
  const me = useCurrentUser();
  const logout = useLogout();
  const navigate = useNavigate();
  const [hoverUser, setHoverUser] = useState(false);
  const [hoverLogout, setHoverLogout] = useState(false);

  const crumbs = ["clownify", ...crumbsForPath(location.pathname)];
  const user = me.data;
  const isAdmin = user?.is_admin;
  const balance = useBalance(user?.steam_id);

  return (
    <header
      style={{
        position: "sticky",
        top: 0,
        height: "var(--topbar-h)",
        background: "rgba(11, 11, 14, 0.85)",
        backdropFilter: "blur(8px)",
        WebkitBackdropFilter: "blur(8px)",
        borderBottom: "1px solid var(--border)",
        display: "flex",
        alignItems: "center",
        gap: 16,
        padding: "0 24px",
        zIndex: 5,
      }}
    >
      <Crumbs crumbs={crumbs} />
      <SearchInput />
      <MatchTypeFilter />
      <SeasonFilter />

      <div style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: 8 }}>
        {isAdmin && (
          <Button variant="secondary" size="sm" as={Link} to="/admin">
            <Icon name="bolt" size={12} />
            admin
          </Button>
        )}
        {user && (
          <Link
            to="/skins"
            title="your skins + balance"
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 6,
              padding: "5px 10px",
              borderRadius: "var(--radius-md)",
              border: "1px solid var(--border)",
              background: "var(--surface-1)",
              color: "var(--accent)",
              fontFamily: "var(--font-mono)",
              fontSize: 12,
              textDecoration: "none",
              borderBottom: "none",
            }}
          >
            <Icon name="economy" size={13} />
            {balance.data ? fmtCoins(balance.data.balance) : "—"}
          </Link>
        )}
        {user && (
          <Button variant="secondary" size="sm" as={Link} to="/me" title="settings">
            <Icon name="settings" size={12} />
            settings
          </Button>
        )}

        <div style={{ width: 1, height: 24, background: "var(--border)", margin: "0 4px" }} />

        {user ? (
          <>
            <Link
              to={`/players/${user.steam_id}`}
              onMouseEnter={() => setHoverUser(true)}
              onMouseLeave={() => setHoverUser(false)}
              title="open your profile"
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                padding: "4px 8px 4px 4px",
                borderRadius: "var(--radius-md)",
                background: hoverUser ? "var(--surface-2)" : "transparent",
                textDecoration: "none",
                borderBottom: "none",
                transition: "background var(--dur-fast) var(--ease-out)",
              }}
            >
              <Avatar player={user} size={26} />
              <span style={{ fontSize: 13, color: "var(--fg-1)" }}>{displayName(user)}</span>
            </Link>
            <button
              type="button"
              onClick={async () => {
                await logout.mutateAsync();
                navigate("/");
              }}
              disabled={logout.isPending}
              onMouseEnter={() => setHoverLogout(true)}
              onMouseLeave={() => setHoverLogout(false)}
              title="sign out"
              style={{
                display: "inline-flex",
                alignItems: "center",
                padding: "6px 8px",
                background: hoverLogout ? "var(--surface-2)" : "transparent",
                color: "var(--fg-3)",
                border: "none",
                borderRadius: "var(--radius-md)",
                cursor: "pointer",
                transition: "all var(--dur-fast) var(--ease-out)",
              }}
            >
              <Icon name="logout" size={14} />
            </button>
          </>
        ) : (
          <Button variant="primary" size="sm" as="a" href="/api/auth/steam/login">
            sign in
          </Button>
        )}
      </div>
    </header>
  );
}

function Crumbs({ crumbs }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
      {crumbs.map((c, i) => {
        const isLast = i === crumbs.length - 1;
        return (
          <span key={i} style={{ display: "inline-flex", alignItems: "center", gap: 8, minWidth: 0 }}>
            <span
              style={{
                fontSize: 13,
                color: isLast ? "var(--fg-1)" : "var(--fg-3)",
                fontFamily: isLast ? "var(--font-sans)" : "var(--font-mono)",
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
                maxWidth: 280,
              }}
            >
              {c}
            </span>
            {!isLast && <span style={{ color: "var(--fg-3)" }}>/</span>}
          </span>
        );
      })}
    </div>
  );
}

function SearchInput() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const rootRef = useRef(null);
  const inputRef = useRef(null);
  const navigate = useNavigate();
  const players = usePlayers();

  // Client-side player search. Backend doesn't expose a global search endpoint;
  // we have the friend roster cached anyway, so match Steam handle / alias /
  // steam_id locally and offer keyboard-nav suggestions. If we ever add a
  // server-side search (match IDs, share codes), this dropdown gets more rows.
  const matches = useMemo(() => {
    const query = q.trim().toLowerCase();
    if (!query) return [];
    const list = (players.data ?? []).filter((p) => p.is_friend !== false);
    return list
      .filter((p) => {
        const hay = [p.display_name, p.alias, p.steam_id]
          .filter(Boolean)
          .map((s) => s.toLowerCase())
          .join(" ");
        return hay.includes(query);
      })
      .slice(0, 8);
  }, [q, players.data]);

  // Cmd/Ctrl-K focuses the input from anywhere in the app.
  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        inputRef.current?.focus();
        inputRef.current?.select();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  // Click-outside closes the dropdown.
  useEffect(() => {
    if (!open) return;
    const onDoc = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  // Keep highlight in range when matches shrink.
  useEffect(() => {
    if (highlight >= matches.length) setHighlight(0);
  }, [highlight, matches.length]);

  const submit = (player) => {
    if (!player) return;
    setQ("");
    setOpen(false);
    inputRef.current?.blur();
    navigate(`/players/${player.steam_id}`);
  };

  const onKey = (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setHighlight((h) => Math.min(matches.length - 1, h + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setHighlight((h) => Math.max(0, h - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      submit(matches[highlight]);
    } else if (e.key === "Escape") {
      setOpen(false);
      inputRef.current?.blur();
    }
  };

  return (
    <div ref={rootRef} style={{ flex: 1, maxWidth: 360, position: "relative" }}>
      <Icon
        name="search"
        size={14}
        style={{
          position: "absolute",
          left: 10,
          top: "50%",
          transform: "translateY(-50%)",
          color: "var(--fg-3)",
        }}
      />
      <input
        ref={inputRef}
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
          setHighlight(0);
        }}
        onFocus={(e) => {
          setOpen(true);
          e.target.style.borderColor = "var(--accent)";
        }}
        onBlur={(e) => (e.target.style.borderColor = "var(--border)")}
        onKeyDown={onKey}
        placeholder="search players…"
        style={{
          width: "100%",
          background: "var(--surface-1)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-xs)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-sans)",
          fontSize: 13,
          padding: "7px 10px 7px 32px",
          outline: "none",
        }}
      />
      <span
        style={{
          position: "absolute",
          right: 8,
          top: "50%",
          transform: "translateY(-50%)",
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          border: "1px solid var(--border)",
          padding: "1px 5px",
          borderRadius: 3,
          pointerEvents: "none",
        }}
      >
        ⌘K
      </span>

      {open && q.trim() && (
        <div
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            left: 0,
            right: 0,
            background: "var(--surface-1)",
            border: "1px solid var(--border-strong)",
            borderRadius: "var(--radius-md)",
            boxShadow: "var(--shadow-overlay)",
            padding: 6,
            zIndex: 30,
            maxHeight: 320,
            overflowY: "auto",
          }}
        >
          {matches.length === 0 ? (
            <div
              style={{
                padding: "12px 10px",
                fontFamily: "var(--font-mono)",
                fontSize: 12,
                color: "var(--fg-3)",
                textAlign: "center",
              }}
            >
              no players match &ldquo;{q.trim()}&rdquo;.
            </div>
          ) : (
            matches.map((p, i) => (
              <SearchHit
                key={p.steam_id}
                player={p}
                active={i === highlight}
                onClick={() => submit(p)}
                onMouseEnter={() => setHighlight(i)}
              />
            ))
          )}
        </div>
      )}
    </div>
  );
}

function SearchHit({ player, active, onClick, onMouseEnter }) {
  const alias = aliasTag(player);
  return (
    <div
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
      onMouseEnter={onMouseEnter}
      style={{
        display: "grid",
        gridTemplateColumns: "auto 1fr",
        gap: 10,
        alignItems: "center",
        padding: "7px 8px",
        borderRadius: "var(--radius-sm)",
        background: active ? "var(--surface-2)" : "transparent",
        cursor: "pointer",
        transition: "background var(--dur-fast) var(--ease-out)",
      }}
    >
      <Avatar player={player} size={24} />
      <div style={{ minWidth: 0 }}>
        <div
          style={{
            fontSize: 13,
            color: "var(--fg-1)",
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {displayName(player)}
        </div>
        {alias && (
          <div
            style={{
              fontFamily: "var(--font-mono)",
              fontSize: 10,
              color: "var(--fg-3)",
            }}
          >
            aka {alias}
          </div>
        )}
      </div>
    </div>
  );
}

function crumbsForPath(pathname) {
  // Path-to-crumbs lookup. Keep the route set small and explicit; the cost
  // of a missing path is one missing breadcrumb, not a runtime crash.
  if (pathname === "/" || pathname === "") return ["feed"];
  const parts = pathname.split("/").filter(Boolean);
  switch (parts[0]) {
    case "match":
      // `/match/:id/*` — show a short match id in the trail
      return ["feed", parts[1] ? `match · ${parts[1].slice(0, 8)}` : "match"];
    case "players":
      return parts[1] ? ["players", parts[1]] : ["players"];
    case "records":
      return ["records"];
    case "synergy":
      return ["synergy"];
    case "skins":
      return ["skins"];
    case "admin":
      return ["admin"];
    case "me":
      return ["me"];
    case "onboarding":
      return ["onboarding"];
    default:
      return [parts.join(" / ")];
  }
}
