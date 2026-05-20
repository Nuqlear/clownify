// First-time onboarding form. Friend pastes their CS2 Premier auth code +
// latest share code; we shape-validate client-side, then POST /api/onboarding.
// On success we navigate to the feed (the friend is now activated and the
// ingest worker will pick them up on the next poll tick).

import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useCurrentUser, useSubmitOnboarding } from "../api/queries.js";
import { Card, CardLabel } from "../components/ui/Card.jsx";
import { Button } from "../components/ui/Button.jsx";
import { CredentialHelp } from "../components/CredentialHelp.jsx";
import { ErrorBox, Loading } from "../components/Loading.jsx";
import { displayName, isValidAuthCode, isValidShareCode } from "../lib/format.js";

export function Onboarding() {
  const me = useCurrentUser();
  const submit = useSubmitOnboarding();
  const navigate = useNavigate();
  const [authCode, setAuthCode] = useState("");
  const [shareCode, setShareCode] = useState("");
  const [touched, setTouched] = useState(false);

  if (me.isLoading) return <Loading label="loading…" />;
  if (!me.data) return null; // ProtectedRoute already handled it

  const authOk = isValidAuthCode(authCode);
  const shareOk = isValidShareCode(shareCode);
  const canSubmit = authOk && shareOk && !submit.isPending;

  return (
    <div style={{ maxWidth: 600, margin: "0 auto", display: "flex", flexDirection: "column", gap: 16 }}>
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
          welcome, {displayName(me.data)}.
        </h1>
        <p style={{ fontSize: 14, color: "var(--fg-2)", marginTop: 8, lineHeight: 1.5 }}>
          share your codes once. clownify pulls every new premier match from
          here on.
        </p>
      </div>

      <Card>
        <CardLabel>your credentials</CardLabel>
        <CredentialHelp defaultOpen />
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setTouched(true);
            if (!canSubmit) return;
            await submit.mutateAsync({
              auth_code: authCode,
              latest_share_code: shareCode,
            });
            navigate("/", { replace: true });
          }}
          style={{ display: "grid", gap: 14 }}
        >
          <Field
            label="premier auth code"
            value={authCode}
            onChange={setAuthCode}
            placeholder="AAAA-BBBBB-CCCC"
            invalid={touched && !authOk}
            invalidMsg="doesn't match the AAAA-BBBBB-CCCC shape."
          />
          <Field
            label="latest share code"
            value={shareCode}
            onChange={setShareCode}
            placeholder="CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"
            invalid={touched && !shareOk}
            invalidMsg="doesn't match the CSGO-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX shape."
          />
          {submit.isError && <ErrorBox error={submit.error} />}
          <div>
            <Button variant="primary" type="submit" disabled={!canSubmit}>
              {submit.isPending ? "activating…" : "activate"}
            </Button>
          </div>
        </form>
      </Card>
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
