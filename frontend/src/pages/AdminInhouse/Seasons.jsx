// Inhouse seasons admin page.
//
// `/admin/inhouse/seasons` — list every season; one row per season,
// active row callout, "Start new season" / "Close active season"
// affordances at the top. Closing the active season requires a
// confirmation dialog (closing terminates rating updates for that
// season; design D6 is non-destructive but the UI gates the click).

import { useState } from "react";
import { Link } from "react-router-dom";
import {
  useInhouseSeasons,
  useStartInhouseSeason,
  useCloseActiveInhouseSeason,
} from "../../api/queries.js";
import { Card, CardLabel } from "../../components/ui/Card.jsx";
import { Button } from "../../components/ui/Button.jsx";
import { Chip } from "../../components/ui/Chip.jsx";
import { ErrorBox, Loading } from "../../components/Loading.jsx";
import { fmtDateTime } from "../../lib/format.js";

export function Seasons() {
  const seasons = useInhouseSeasons();
  const start = useStartInhouseSeason();
  const close = useCloseActiveInhouseSeason();
  const [confirmClose, setConfirmClose] = useState(false);

  const items = seasons.data?.items ?? [];
  const active = items.find((s) => s.is_active) ?? null;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <Header />

      <Card>
        <CardLabel>start new season</CardLabel>
        <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)", flex: 1 }}>
            seasons are identified by id + start date. starting opens the next sequential season.
          </span>
          <Button
            variant="primary"
            disabled={active != null || start.isPending}
            onClick={() => start.mutate({})}
          >
            {start.isPending ? "starting…" : "start season"}
          </Button>
        </div>
        {active != null && (
          <div style={{ marginTop: 8, fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
            close the active season before starting a new one.
          </div>
        )}
        {start.error && <ErrorBox error={start.error} />}
      </Card>

      <Card>
        <CardLabel>active season</CardLabel>
        {active ? (
          <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap" }}>
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 16, color: "var(--fg-1)" }}>season {active.id}</div>
              <div style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
                started {fmtDateTime(active.started_at)}
              </div>
            </div>
            <Link
              to="/"
              style={{ fontSize: 12, color: "var(--accent)" }}
            >
              feed →
            </Link>
            {!confirmClose ? (
              <Button variant="danger" onClick={() => setConfirmClose(true)}>
                close season
              </Button>
            ) : (
              <div style={{ display: "flex", gap: 8 }}>
                <Button variant="ghost" onClick={() => setConfirmClose(false)}>
                  cancel
                </Button>
                <Button
                  variant="danger"
                  disabled={close.isPending}
                  onClick={() =>
                    close.mutate(undefined, {
                      onSuccess: () => setConfirmClose(false),
                    })
                  }
                >
                  {close.isPending ? "closing…" : "confirm close"}
                </Button>
              </div>
            )}
          </div>
        ) : (
          <div style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)" }}>
            no active season — create one above to enable inhouse lobbies.
          </div>
        )}
        {close.error && <ErrorBox error={close.error} />}
      </Card>

      <Card>
        <CardLabel>all seasons</CardLabel>
        {seasons.isLoading && <Loading label="loading seasons…" />}
        {seasons.isError && <ErrorBox error={seasons.error} />}
        {seasons.isSuccess && items.length === 0 && (
          <div style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)" }}>
            no seasons yet.
          </div>
        )}
        {items.length > 0 && (
          <div style={{ display: "flex", flexDirection: "column" }}>
            {items.map((s) => (
              <SeasonRow key={s.id} season={s} />
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function Header() {
  return (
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
        inhouse seasons
      </h1>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 12,
          color: "var(--fg-3)",
          marginTop: 4,
        }}
      >
        at most one season open · rating writes scoped to the lobby&rsquo;s season · closing terminates updates
      </div>
    </div>
  );
}

function SeasonRow({ season }) {
  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "1fr auto auto auto",
        alignItems: "center",
        gap: 12,
        padding: "10px 4px",
        borderBottom: "1px solid var(--border)",
        color: "inherit",
      }}
    >
      <div>
        <div style={{ fontSize: 14, color: "var(--fg-1)" }}>season {season.id}</div>
      </div>
      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
        started {fmtDateTime(season.started_at)}
      </span>
      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>
        {season.ended_at ? `ended ${fmtDateTime(season.ended_at)}` : "—"}
      </span>
      <Chip tone={season.is_active ? "positive" : "neutral"}>
        {season.is_active ? "active" : "closed"}
      </Chip>
    </div>
  );
}
