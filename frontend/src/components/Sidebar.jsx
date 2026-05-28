// Fixed-left navigation. Three primary read routes; admin lives in the
// topbar instead.
//
// Per design.md D19 / web-ui spec "Shell layout".

import { NavLink } from "react-router-dom";
import { Icon } from "./ui/Icon.jsx";
import { usePlayers } from "../api/queries.js";

const NAV = [
  { to: "/",        icon: "list",   label: "feed",    end: true },
  { to: "/records", icon: "trophy", label: "records" },
  { to: "/synergy", icon: "link",   label: "synergy" },
  { to: "/skins",   icon: "economy", label: "skins" },
  { to: "/players", icon: "users",  label: "players" },
];

export function Sidebar() {
  const players = usePlayers();
  const friendCount = (players.data ?? []).filter((p) => p.is_friend !== false).length;

  return (
    <aside
      style={{
        position: "fixed",
        left: 0,
        top: 0,
        bottom: 0,
        width: "var(--sidebar-w)",
        background: "var(--bg)",
        borderRight: "1px solid var(--border)",
        padding: "16px 12px",
        display: "flex",
        flexDirection: "column",
        gap: 2,
        zIndex: 10,
      }}
    >
      <Brand />

      <nav style={{ display: "flex", flexDirection: "column", gap: 2, marginTop: 8 }}>
        {NAV.map((item) => (
          <NavItem
            key={item.to}
            to={item.to}
            icon={item.icon}
            label={item.label}
            end={item.end}
            count={item.to === "/players" ? friendCount || null : null}
          />
        ))}
      </nav>
    </aside>
  );
}

function Brand() {
  return (
    <NavLink
      to="/"
      style={{
        display: "flex",
        alignItems: "center",
        gap: 10,
        padding: "4px 8px 18px",
        textDecoration: "none",
        borderBottom: "none",
      }}
    >
      <span
        aria-hidden="true"
        style={{
          fontSize: 22,
          lineHeight: 1,
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        🤡
      </span>
      <span
        style={{
          fontWeight: 600,
          fontSize: 17,
          letterSpacing: "-0.03em",
          color: "var(--fg-0)",
        }}
      >
        clownify
      </span>
    </NavLink>
  );
}

function NavItem({ to, icon, label, count, end }) {
  return (
    <NavLink
      to={to}
      end={end}
      style={({ isActive }) => ({
        display: "flex",
        alignItems: "center",
        gap: 10,
        padding: "8px 10px",
        borderRadius: "var(--radius-md)",
        background: isActive ? "var(--surface-2)" : "transparent",
        color: isActive ? "var(--fg-0)" : "var(--fg-2)",
        fontSize: 14,
        textDecoration: "none",
        borderBottom: "none",
        transition: "all var(--dur-fast) var(--ease-out)",
      })}
    >
      {({ isActive }) => (
        <>
          <Icon name={icon} size={15} />
          <span>{label}</span>
          {count != null && (
            <span
              style={{
                marginLeft: "auto",
                fontFamily: "var(--font-mono)",
                fontSize: 11,
                color: isActive ? "var(--fg-2)" : "var(--fg-3)",
              }}
            >
              {count}
            </span>
          )}
        </>
      )}
    </NavLink>
  );
}

