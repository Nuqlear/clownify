// /me — settings: shows code-on-file status + a credentials-rotation form.
// Profile lives at /players/:steam_id; this page is settings only.

import { useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { useCurrentUser, useUpdateMyCredentials } from "../api/queries.js";
import { Card, CardLabel } from "../components/ui/Card.jsx";
import { Avatar } from "../components/ui/Avatar.jsx";
import { Button } from "../components/ui/Button.jsx";
import { Chip } from "../components/ui/Chip.jsx";
import { Icon } from "../components/ui/Icon.jsx";
import { ErrorBox, Loading } from "../components/Loading.jsx";
import { CredentialHelp } from "../components/CredentialHelp.jsx";
import { aliasTag, displayName, isValidAuthCode, isValidShareCode } from "../lib/format.js";

export function Me() {
  const me = useCurrentUser();
  const update = useUpdateMyCredentials();
  const [authCode, setAuthCode] = useState("");
  const [shareCode, setShareCode] = useState("");
  const [touched, setTouched] = useState(false);

  if (me.isLoading) return <Loading label="loading…" />;
  if (!me.data) return null;

  const u = me.data;
  // No codes yet → the rotate-credentials form makes no sense; bounce the
  // user to the first-time onboarding flow instead.
  if (u.is_friend && !u.is_onboarded) {
    return <Navigate to="/onboarding" replace />;
  }
  const authOk = isValidAuthCode(authCode);
  const shareOk = isValidShareCode(shareCode);
  const canSubmit = authOk && shareOk && !update.isPending;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      <Card>
        <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
          <Avatar player={u} size={64} />
          <div style={{ flex: 1, minWidth: 240 }}>
            <h1
              style={{
                fontSize: 28,
                fontWeight: 600,
                color: "var(--fg-0)",
                letterSpacing: "-0.02em",
                margin: 0,
              }}
            >
              {displayName(u)}
            </h1>
            {aliasTag(u) && (
              <div
                style={{
                  fontFamily: "var(--font-mono)",
                  fontSize: 12,
                  color: "var(--fg-3)",
                  marginTop: 4,
                }}
              >
                aka <span style={{ color: "var(--fg-2)" }}>{aliasTag(u)}</span>
              </div>
            )}
            <div style={{ display: "flex", gap: 6, marginTop: 10, flexWrap: "wrap" }}>
              {u.is_admin && <Chip tone="accent">admin</Chip>}
              {u.is_friend && <Chip tone="neutral">friend</Chip>}
            </div>
          </div>
          <Button as={Link} to={`/players/${u.steam_id}`} variant="secondary" size="sm">
            <Icon name="user" size={12} />
            your profile
          </Button>
        </div>
      </Card>

      <Card>
        <CardLabel>your codes</CardLabel>
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 6,
            marginBottom: 16,
            fontFamily: "var(--font-mono)",
            fontSize: 13,
          }}
        >
          <StatusLine ok label="steam linked" />
          <StatusLine ok={!!u.has_auth_code} label="cs2 auth code on file" />
          <StatusLine ok={!!u.has_latest_share_code} label="latest share code on file" />
        </div>
        <CardLabel>rotate your codes</CardLabel>
        <p style={{ fontSize: 13, color: "var(--fg-2)", marginBottom: 14, lineHeight: 1.5 }}>
          update your cs2 auth code and latest share code — e.g. after
          regenerating the auth code on Steam Support. case-sensitive; paste
          exactly.
        </p>
        <CredentialHelp />

        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setTouched(true);
            if (!canSubmit) return;
            await update.mutateAsync({
              auth_code: authCode,
              latest_share_code: shareCode,
            });
            setAuthCode("");
            setShareCode("");
            setTouched(false);
          }}
          style={{ display: "grid", gap: 14, maxWidth: 480 }}
        >
          <Field
            label="new auth code"
            value={authCode}
            onChange={setAuthCode}
            placeholder="AAAA-BBBBB-CCCC"
            invalid={touched && !authOk}
            invalidMsg="doesn't match the AAAA-BBBBB-CCCC shape."
          />
          <Field
            label="new latest share code"
            value={shareCode}
            onChange={setShareCode}
            placeholder="CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"
            invalid={touched && !shareOk}
            invalidMsg="doesn't match the CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX shape."
          />
          {update.isError && <ErrorBox error={update.error} />}
          {update.isSuccess && (
            <div
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 12,
                color: "var(--positive)",
              }}
            >
              saved.
            </div>
          )}
          <div>
            <Button variant="primary" type="submit" disabled={!canSubmit}>
              {update.isPending ? "saving…" : "save"}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

function StatusLine({ ok, label }) {
  const color = ok ? "var(--positive)" : "var(--fg-3)";
  const mark = ok ? "✓" : "·";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, color }}>
      <span style={{ width: 12, textAlign: "center" }}>{mark}</span>
      <span>{label}</span>
    </div>
  );
}

function Field({ label, value, onChange, placeholder, invalid, invalidMsg }) {
  return (
    <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
        }}
      >
        {label}
      </span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
        style={{
          background: "var(--surface-2)",
          border: "1px solid " + (invalid ? "var(--negative)" : "var(--border)"),
          borderRadius: "var(--radius-xs)",
          color: "var(--fg-1)",
          fontFamily: "var(--font-mono)",
          fontSize: 13,
          padding: "8px 12px",
          outline: "none",
        }}
      />
      {invalid && (
        <span
          style={{
            fontFamily: "var(--font-mono)",
            fontSize: 11,
            color: "var(--negative)",
          }}
        >
          {invalidMsg}
        </span>
      )}
    </label>
  );
}
