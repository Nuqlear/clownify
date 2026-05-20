// Friend-facing "how do i get my premier auth code + share code?" callout.
// Used on /me (rotate) and /onboarding (first-time). Expandable so it doesn't
// dominate the form for someone who already knows the dance.

import { useState } from "react";
import { Icon } from "./ui/Icon.jsx";

export function CredentialHelp({ defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <details
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      style={{
        background: "var(--surface-2)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-md)",
        marginBottom: 18,
        overflow: "hidden",
      }}
    >
      <summary
        style={{
          listStyle: "none",
          display: "flex",
          alignItems: "center",
          gap: 8,
          padding: "12px 16px",
          fontSize: 13,
          fontWeight: 500,
          color: "var(--fg-1)",
          cursor: "pointer",
          userSelect: "none",
        }}
      >
        <Icon name={open ? "chevronD" : "chevronR"} size={14} />
        how do I get these?
      </summary>
      <div
        style={{
          padding: "4px 18px 18px",
          display: "flex",
          flexDirection: "column",
          gap: 20,
        }}
      >
        <HelpBlock title="where to find them">
          <HelpStep n={1}>
            open{" "}
            <ExtLink href="https://help.steampowered.com/en/wizard/HelpWithGame/?appid=730">
              Steam Support &rarr; CS2
            </ExtLink>
            .
          </HelpStep>
          <HelpStep n={2}>
            click <Tag>manage my authentication codes</Tag>.
          </HelpStep>
          <HelpStep n={3}>sign in to Steam if prompted.</HelpStep>
          <HelpStep n={4}>
            copy your <Tag>authentication code</Tag> and{" "}
            <Tag>last known share code</Tag>.
          </HelpStep>
          <HelpNote>
            the auth code is a Valve-issued consent token, not your password —
            safe to paste. share codes are case-sensitive (Valve's alphabet
            mixes upper + lower letters), so paste exactly; don't retype.
          </HelpNote>
        </HelpBlock>
      </div>
    </details>
  );
}

function HelpBlock({ title, subtitle, children }) {
  return (
    <div>
      <div
        style={{
          display: "flex",
          alignItems: "baseline",
          justifyContent: "space-between",
          gap: 12,
          marginBottom: 12,
          paddingBottom: 8,
          borderBottom: "1px solid var(--border)",
        }}
      >
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--fg-3)",
            textTransform: "uppercase",
            letterSpacing: "0.08em",
          }}
        >
          {title}
        </span>
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 12,
            color: "var(--fg-muted)",
          }}
        >
          {subtitle}
        </span>
      </div>
      <ol
        style={{
          listStyle: "none",
          padding: 0,
          margin: 0,
          display: "flex",
          flexDirection: "column",
          gap: 8,
        }}
      >
        {children}
      </ol>
    </div>
  );
}

function HelpStep({ n, children }) {
  return (
    <li
      style={{
        display: "flex",
        gap: 12,
        alignItems: "baseline",
        fontSize: 14,
        color: "var(--fg-1)",
        lineHeight: 1.5,
      }}
    >
      <span
        style={{
          flexShrink: 0,
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 13,
          color: "var(--fg-3)",
          width: 16,
          textAlign: "right",
        }}
      >
        {n}.
      </span>
      <span>{children}</span>
    </li>
  );
}

function HelpNote({ children }) {
  return (
    <li
      style={{
        listStyle: "none",
        marginTop: 6,
        padding: "8px 12px",
        background: "var(--surface-3)",
        borderRadius: "var(--radius-sm)",
        fontSize: 13,
        color: "var(--fg-2)",
        lineHeight: 1.5,
      }}
    >
      {children}
    </li>
  );
}

function Tag({ children }) {
  return (
    <span
      style={{
        fontFamily: "var(--font-mono)",
        background: "var(--surface-3)",
        padding: "1px 6px",
        borderRadius: "var(--radius-xs)",
        fontSize: 13,
        color: "var(--fg-0)",
      }}
    >
      {children}
    </span>
  );
}

function ExtLink({ href, children }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      style={{ color: "var(--fg-0)", textDecoration: "underline" }}
    >
      {children}
    </a>
  );
}
