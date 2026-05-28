// One case, styled after CS gambling sites: a centered hero (case art →
// opening reel → reveal), then the full drop table with per-item chances.

import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Button, Coin } from "../components/ui/index.js";
import { Icon } from "../components/ui/Icon.jsx";
import { fmtCoins } from "../lib/format.js";
import { SkinTile } from "../components/skins/SkinTile.jsx";
import { CaseRoller } from "../components/skins/CaseRoller.jsx";
import {
  useBalance,
  useCases,
  useCurrentUser,
  useEquipSkin,
  useOpenCase,
  useSellSkin,
} from "../api/queries.js";

function chanceLabel(weight, total) {
  const pct = (weight / total) * 100;
  return pct >= 1 ? `${pct.toFixed(1)}%` : `${pct.toFixed(2)}%`;
}

export function CaseDetail() {
  const { key } = useParams();
  const me = useCurrentUser();
  const steamId = me.data?.steam_id;
  const cases = useCases();
  const balance = useBalance(steamId);
  const open = useOpenCase(steamId);
  const sell = useSellSkin(steamId);
  const equip = useEquipSkin(steamId);

  const [phase, setPhase] = useState("idle"); // idle | rolling | done
  const [result, setResult] = useState(null);

  const box = (cases.data ?? []).find((c) => c.key === key);
  const total = useMemo(() => (box ? box.items.reduce((s, it) => s + it.weight, 0) : 0), [box]);
  const sortedItems = useMemo(
    () => (box ? [...box.items].sort((a, b) => b.catalog.tier - a.catalog.tier || b.catalog.price - a.catalog.price) : []),
    [box],
  );

  if (cases.isLoading) return <div style={{ color: "var(--fg-3)" }}>loading…</div>;
  if (!box) {
    return (
      <div>
        <p style={{ color: "var(--fg-3)" }}>no such case.</p>
        <Link to="/skins">← back to skins</Link>
      </div>
    );
  }

  const bal = balance.data?.balance;
  const afford = bal != null && bal >= box.price;

  const onOpen = async () => {
    setResult(null);
    setPhase("rolling");
    try {
      const r = await open.mutateAsync(box.key);
      setResult(r);
    } catch {
      setPhase("idle");
    }
  };

  return (
    <div>
      <Button variant="ghost" size="sm" as={Link} to="/skins?tab=cases" style={{ padding: "4px 8px", color: "var(--fg-3)" }}>
        <Icon name="arrowL" size={12} /> back to cases
      </Button>

      <div style={{ textAlign: "center" }}>
        <h1 style={{ fontSize: 30, fontWeight: 700, letterSpacing: "-0.02em", textTransform: "uppercase", margin: "6px 0 20px", color: "var(--fg-0)" }}>
          {box.name}
        </h1>

        {phase === "rolling" && result ? (
          // The reel spans the full content width (like the real sites).
          <div style={{ minHeight: 200 }}>
            <CaseRoller items={box.items} won={result.skin} onDone={() => setPhase("done")} />
          </div>
        ) : (
          <div style={{ maxWidth: 780, margin: "0 auto", minHeight: 200 }}>
            {phase === "done" && result ? (
              <Reveal
                result={result}
                onSell={async () => { await sell.mutateAsync(result.skin.id); setPhase("idle"); setResult(null); }}
                onEquip={() => equip.mutate(result.skin.id)}
              />
            ) : (
              box.image_url && (
                <div style={{ position: "relative", display: "flex", justifyContent: "center", padding: "8px 0" }}>
                  <div
                    style={{
                      position: "absolute",
                      inset: "6% 0",
                      background:
                        "radial-gradient(50% 42% at 50% 48%, color-mix(in oklab, var(--accent) 22%, transparent) 0%, transparent 72%)",
                      pointerEvents: "none",
                    }}
                  />
                  <img
                    src={box.image_url}
                    alt={box.name}
                    style={{
                      position: "relative",
                      width: "auto",
                      maxWidth: 300,
                      maxHeight: 360,
                      aspectRatio: "3 / 4",
                      objectFit: "contain",
                      filter: "drop-shadow(0 16px 36px rgba(0,0,0,0.6))",
                    }}
                  />
                </div>
              )
            )}
          </div>
        )}

        {phase !== "rolling" && (
          <div style={{ marginTop: 20, display: "flex", flexDirection: "column", alignItems: "center", gap: 8 }}>
            <Button variant="primary" onClick={onOpen} disabled={!afford || open.isPending} style={{ fontSize: 15, padding: "10px 28px" }}>
              {afford ? <>open · <Coin /> {fmtCoins(box.price)}</> : "not enough balance"}
            </Button>
            <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)" }}>
              {box.items.length} items
            </span>
          </div>
        )}
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 12, margin: "36px 0 16px" }}>
        <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
        <h2 style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-2)", textTransform: "uppercase", letterSpacing: "0.1em", margin: 0 }}>
          case content
        </h2>
        <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(168px, 1fr))", gap: 12 }}>
        {sortedItems.map((it) => (
          <SkinTile key={it.catalog.id} catalog={it.catalog} price={it.catalog.price} chance={chanceLabel(it.weight, total)} />
        ))}
      </div>
    </div>
  );
}

function Reveal({ result, onSell, onEquip }) {
  return (
    <div style={{ display: "flex", gap: 24, alignItems: "center", justifyContent: "center", flexWrap: "wrap", textAlign: "left" }}>
      <div style={{ width: 200 }}>
        <SkinTile
          catalog={result.skin.catalog}
          wear={result.skin.wear}
          price={result.skin.price}
          stattrak={result.skin.stattrak}
        />
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div style={{ fontSize: 15, color: "var(--fg-1)" }}>
          you unboxed <strong style={{ color: "var(--fg-0)" }}>{result.skin.catalog.display_name}</strong>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <Button variant="primary" onClick={onSell}>sell · <Coin /> {fmtCoins(result.skin.price)}</Button>
          <Button onClick={onEquip}>equip</Button>
        </div>
      </div>
    </div>
  );
}
