// Skins — the gamification hub: balance, inventory (equip / sell), the case
// grid (each links to its own page with the opening reel), and price-based
// upgrades. Behind ProtectedRoute (needs a session to know whose wallet it is).
//
// Skins equipped here load on the inhouse match server only — never Premier.

import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { SectionHeader, Button, Coin, FilterPill } from "../components/ui/index.js";
import { Icon } from "../components/ui/Icon.jsx";
import { useQueryState, codecs } from "../lib/useQueryState.js";
import { SkinTile } from "../components/skins/SkinTile.jsx";
import { UpgradeRing } from "../components/skins/UpgradeRing.jsx";
import { tierLabel, WEAR_ORDER, WEAR_LABEL } from "../lib/tiers.js";
import { fmtRelativeTime, fmtCoins } from "../lib/format.js";
import {
  useBalanceHistory,
  useCases,
  useCurrentUser,
  useEconomyRules,
  useEquipSkin,
  useInventory,
  useSellAllSkins,
  useSellSkin,
  useSkinCatalog,
  useSwapSkin,
  useUnequipSkin,
  useUpgradeOdds,
  useUpgradeSkin,
} from "../api/queries.js";

// CS2 wear bucket → a representative float (mid-band) so a target preview tile
// shows the right condition tag for the chosen float.
const WEAR_MID = { FN: 0.03, MW: 0.11, FT: 0.25, WW: 0.42, BS: 0.72 };

// Quick-pick multipliers for the upgrader: one click selects the catalog skin
// priced closest to stake × N (reference price, free wear roll).
const UPGRADE_MULTIPLIERS = [1.5, 2, 3, 10];

const TABS = [
  { key: "inventory", label: "inventory", icon: "list" },
  { key: "cases", label: "cases", icon: "economy" },
  { key: "upgrade", label: "upgrade", icon: "arrowUp" },
  { key: "swap", label: "swap", icon: "refresh" },
  { key: "history", label: "history", icon: "calendar" },
  { key: "earn", label: "earn", icon: "info" },
];

export function Skins() {
  const me = useCurrentUser();
  const steamId = me.data?.steam_id;
  // URL-backed so the tab survives refresh / shareable links and the case
  // page can return to the cases tab.
  const [tab, setTab] = useQueryState("tab", "inventory");

  return (
    <div>
      <SectionHeader title="skins" />

      <div style={{ display: "flex", gap: 4, borderBottom: "1px solid var(--border)", flexWrap: "wrap", margin: "4px 0 22px" }}>
        {TABS.map((t) => {
          const active = tab === t.key;
          return (
            <button
              key={t.key}
              type="button"
              onClick={() => setTab(t.key)}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                padding: "10px 14px",
                background: "transparent",
                border: "none",
                borderBottom: "2px solid " + (active ? "var(--accent)" : "transparent"),
                marginBottom: -1,
                color: active ? "var(--fg-0)" : "var(--fg-3)",
                fontFamily: "var(--font-sans)",
                fontSize: 13,
                fontWeight: active ? 500 : 400,
                cursor: "pointer",
                transition: "all var(--dur-fast) var(--ease-out)",
              }}
            >
              <Icon name={t.icon} size={13} />
              <span>{t.label}</span>
            </button>
          );
        })}
      </div>

      {!steamId ? (
        <Empty>sign in to manage your skins.</Empty>
      ) : tab === "inventory" ? (
        <InventoryTab steamId={steamId} />
      ) : tab === "cases" ? (
        <CasesTab />
      ) : tab === "upgrade" ? (
        <UpgradeTab steamId={steamId} />
      ) : tab === "swap" ? (
        <SwapTab steamId={steamId} />
      ) : tab === "earn" ? (
        <EarnTab />
      ) : (
        <HistoryTab steamId={steamId} />
      )}
    </div>
  );
}

function Empty({ children }) {
  return (
    <div style={{ padding: 40, textAlign: "center", color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 13 }}>
      {children}
    </div>
  );
}

function EmptyCTA({ children, to, cta }) {
  return (
    <div style={{ padding: "56px 24px", display: "flex", flexDirection: "column", alignItems: "center", gap: 16 }}>
      <div style={{ color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 13, textAlign: "center" }}>
        {children}
      </div>
      {to && (
        <Button variant="primary" as={Link} to={to}>
          {cta}
        </Button>
      )}
    </div>
  );
}

function Note({ children }) {
  return (
    <div
      style={{
        fontSize: 12,
        color: "var(--fg-3)",
        background: "var(--surface-1)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-sm)",
        padding: "8px 12px",
        marginBottom: 16,
      }}
    >
      {children}
    </div>
  );
}

function Grid({ children, min = 170 }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: `repeat(auto-fill, minmax(${min}px, 1fr))`, gap: 12 }}>
      {children}
    </div>
  );
}

function MoneyInput({ value, onChange, placeholder }) {
  return (
    <input
      type="number"
      min={0}
      step="0.01"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      style={{
        background: "var(--surface-1)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-sm)",
        color: "var(--fg-1)",
        fontFamily: "var(--font-mono)",
        fontSize: 12,
        padding: "7px 8px",
        outline: "none",
        width: 70,
      }}
    />
  );
}

function SearchBox({ value, onChange, placeholder, width = 260 }) {
  return (
    <input
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      style={{
        background: "var(--surface-1)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-sm)",
        color: "var(--fg-1)",
        fontFamily: "var(--font-sans)",
        fontSize: 13,
        padding: "7px 12px",
        outline: "none",
        width: "100%",
        maxWidth: width,
      }}
    />
  );
}

// ---------- inventory ----------

function InventoryTab({ steamId }) {
  const inv = useInventory(steamId);
  const equip = useEquipSkin(steamId);
  const unequip = useUnequipSkin(steamId);
  const sell = useSellSkin(steamId);
  const sellAll = useSellAllSkins(steamId);
  // URL-backed filters so they survive refresh + are shareable.
  const [tier, setTier] = useQueryState("tier", null, codecs.number);
  const [q, setQ] = useQueryState("q", "");
  const [equippedOnly, setEquippedOnly] = useQueryState("equipped", false, codecs.bool);

  const skins = inv.data?.skins ?? [];
  const tiers = useMemo(
    () => [...new Set(skins.map((s) => s.catalog.tier))].sort((a, b) => b - a),
    [skins],
  );
  const query = q.trim().toLowerCase();
  const shown = skins.filter(
    (s) =>
      (tier == null || s.catalog.tier === tier) &&
      (!equippedOnly || s.equipped) &&
      (!query || s.catalog.display_name.toLowerCase().includes(query)),
  );
  const shownValue = shown.reduce((sum, s) => sum + s.price, 0);

  const onSellAll = () => {
    if (shown.length === 0 || sellAll.isPending) return;
    const ok = window.confirm(
      `Sell ${shown.length} skin${shown.length > 1 ? "s" : ""} for ${fmtCoins(shownValue)} coins? This can't be undone.`,
    );
    if (ok) sellAll.mutate(shown.map((s) => s.id));
  };

  return (
    <>
      <Note>Equipped skins load on the inhouse match server only — not in Premier.</Note>
      <div style={{ display: "flex", gap: 8, marginBottom: 16, flexWrap: "wrap", alignItems: "center" }}>
        <SearchBox value={q} onChange={setQ} placeholder="search your skins…" width={220} />
        {tiers.length > 1 && (
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <FilterPill active={tier == null} onClick={() => setTier(null)}>all</FilterPill>
            {tiers.map((t) => (
              <FilterPill key={t} active={tier === t} onClick={() => setTier(t)}>{tierLabel(t)}</FilterPill>
            ))}
          </div>
        )}
        <FilterPill active={equippedOnly} onClick={() => setEquippedOnly(!equippedOnly)}>equipped</FilterPill>
        {shown.length > 0 && (
          <Button
            size="sm"
            variant="danger"
            onClick={onSellAll}
            disabled={sellAll.isPending}
            title={`sell the ${shown.length} shown skin${shown.length > 1 ? "s" : ""}`}
            style={{ marginLeft: "auto" }}
          >
            {sellAll.isPending ? "selling…" : "sell all"} · {shown.length} · <Coin /> {fmtCoins(shownValue)}
          </Button>
        )}
      </div>
      {inv.isLoading ? (
        <Empty>loading…</Empty>
      ) : skins.length === 0 ? (
        <EmptyCTA to="/skins?tab=cases" cta="open a case">
          you don't own any skins yet — open a case or win a match.
        </EmptyCTA>
      ) : shown.length === 0 ? (
        <Empty>no skins match.</Empty>
      ) : (
        <Grid>
          {shown.map((skin) => (
            <SkinTile
              key={skin.id}
              catalog={skin.catalog}
              wear={skin.wear}
              price={skin.price}
              stattrak={skin.stattrak}
              equipped={skin.equipped}
              footer={
                <div style={{ display: "flex", gap: 6 }}>
                  {skin.catalog.weapon_defindex !== 0 &&
                    (skin.equipped ? (
                      <Button size="sm" variant="danger" disabled={unequip.isPending} onClick={() => unequip.mutate(skin.catalog.weapon_defindex)}>
                        unequip
                      </Button>
                    ) : (
                      <Button size="sm" disabled={equip.isPending} onClick={() => equip.mutate(skin.id)}>
                        equip
                      </Button>
                    ))}
                  <Button size="sm" variant="ghost" disabled={sell.isPending} onClick={() => sell.mutate(skin.id)} title={`sell for ${fmtCoins(skin.price)}`}>
                    sell
                  </Button>
                </div>
              }
            />
          ))}
        </Grid>
      )}
    </>
  );
}

// ---------- cases ----------

function CasesTab() {
  const cases = useCases();
  return (
    <Grid min={240}>
      {(cases.data ?? []).map((c) => (
        <CaseCard key={c.key} c={c} />
      ))}
    </Grid>
  );
}

// No card chrome — the art already reads as a case. Just the floating art (lifts
// + glows on hover), the name, count, and an outlined price pill that fills in.
function CaseCard({ c }) {
  const [hover, setHover] = useState(false);
  return (
    <Link
      to={`/skins/cases/${c.key}`}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        textDecoration: "none",
        borderBottom: "none",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 8,
        textAlign: "center",
        padding: "8px 8px 18px",
      }}
    >
      {c.image_url && (
        <div style={{ position: "relative", width: "100%", display: "flex", justifyContent: "center" }}>
          <div
            style={{
              position: "absolute",
              inset: "8% 0 4%",
              background:
                "radial-gradient(58% 46% at 50% 46%, color-mix(in oklab, var(--accent) 30%, transparent) 0%, transparent 72%)",
              opacity: hover ? 1 : 0,
              transition: "opacity var(--dur-fast) var(--ease-out)",
              pointerEvents: "none",
            }}
          />
          <img
            src={c.image_url}
            alt={c.name}
            style={{
              position: "relative",
              width: "100%",
              maxWidth: 270,
              aspectRatio: "3 / 4",
              objectFit: "contain",
              filter: hover
                ? "drop-shadow(0 18px 38px rgba(0,0,0,0.6))"
                : "drop-shadow(0 10px 24px rgba(0,0,0,0.5))",
              transform: hover ? "translateY(-6px) scale(1.03)" : "none",
              transition: "transform var(--dur-fast) var(--ease-out), filter var(--dur-fast) var(--ease-out)",
            }}
          />
        </div>
      )}
      <div style={{ fontSize: 19, color: "var(--fg-0)", fontWeight: 700, letterSpacing: "-0.01em", textTransform: "uppercase" }}>
        {c.name}
      </div>
      <div style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)" }}>{c.items.length} items</div>
      <div
        style={{
          marginTop: 4,
          fontFamily: "var(--font-mono)",
          fontSize: 15,
          fontWeight: 600,
          color: hover ? "var(--on-accent)" : "var(--accent)",
          background: hover ? "var(--accent)" : "transparent",
          border: "1px solid var(--accent)",
          borderRadius: 999,
          padding: "7px 22px",
          transition: "background var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out)",
        }}
      >
        <Coin size={14} /> {fmtCoins(c.price)}
      </div>
    </Link>
  );
}

// ---------- history ----------

const REASON_LABEL = {
  win: "Match win",
  draw: "Match draw",
  crown: "Crown award",
  clown: "Clown award",
  vote: "Voted",
  starter: "Starter bonus",
  sell: "Sold skin",
  admin: "Admin adjustment",
  case_open: "Opened case",
  upgrade_fee: "Upgrade fee",
  swap: "Skin swap",
};

function HistoryTab({ steamId }) {
  const [topupsOnly, setTopupsOnly] = useQueryState("topups", false, codecs.bool);
  const history = useBalanceHistory(steamId, { topupsOnly });
  const entries = history.data?.pages.flatMap((p) => p.entries) ?? [];

  // Infinite-scroll sentinel (same pattern as the feed).
  const sentinel = useRef(null);
  useEffect(() => {
    if (!sentinel.current || !history.hasNextPage) return;
    const obs = new IntersectionObserver(
      (es) => {
        if (es[0].isIntersecting && !history.isFetchingNextPage) history.fetchNextPage();
      },
      { rootMargin: "200px" },
    );
    obs.observe(sentinel.current);
    return () => obs.disconnect();
  }, [history.hasNextPage, history.isFetchingNextPage, history.fetchNextPage]);

  return (
    <>
      <div style={{ display: "flex", gap: 6, marginBottom: 14 }}>
        <FilterPill active={topupsOnly} onClick={() => setTopupsOnly(!topupsOnly)}>
          topups only
        </FilterPill>
      </div>
      {history.isLoading ? (
        <Empty>loading…</Empty>
      ) : entries.length === 0 ? (
        <Empty>{topupsOnly ? "no topups yet." : "no balance activity yet."}</Empty>
      ) : (
        <>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <thead>
              <tr style={{ borderBottom: "1px solid var(--border)" }}>
                {["when", "reason", "amount"].map((h, i) => (
                  <th
                    key={h}
                    style={{
                      textAlign: i === 2 ? "right" : "left",
                      padding: "8px 10px",
                      color: "var(--fg-3)",
                      fontFamily: "var(--font-mono)",
                      fontSize: 10,
                      textTransform: "uppercase",
                      letterSpacing: "0.08em",
                    }}
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.id} style={{ borderBottom: "1px solid var(--border)" }}>
                  <td style={{ padding: "7px 10px", color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 12 }}>
                    {fmtRelativeTime(e.created_at)}
                  </td>
                  <td style={{ padding: "7px 10px", color: "var(--fg-1)" }}>{REASON_LABEL[e.reason] ?? e.reason}</td>
                  <td
                    style={{
                      padding: "7px 10px",
                      textAlign: "right",
                      fontFamily: "var(--font-mono)",
                      color: e.amount >= 0 ? "var(--positive)" : "var(--negative)",
                    }}
                  >
                    {e.amount >= 0 ? "+" : "−"}
                    <Coin /> {fmtCoins(Math.abs(e.amount))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div ref={sentinel} style={{ height: 1 }} />
          {history.isFetchingNextPage && <Empty>loading…</Empty>}
          {!history.hasNextPage && (
            <div style={{ textAlign: "center", padding: 14, color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 11 }}>
              — end of history —
            </div>
          )}
        </>
      )}
    </>
  );
}

// ---------- earn (how balance works) ----------

function EarnRow({ label, desc, amount, badge }) {
  return (
    <div style={{ display: "flex", alignItems: "flex-start", gap: 12, padding: "13px 0", borderBottom: "1px solid var(--border)" }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span style={{ color: "var(--fg-0)", fontSize: 14, fontWeight: 500 }}>{label}</span>
          {badge && (
            <span
              style={{
                fontFamily: "var(--font-mono)",
                fontSize: 10,
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                color: "var(--fg-3)",
                border: "1px solid var(--border)",
                borderRadius: 999,
                padding: "1px 7px",
              }}
            >
              {badge}
            </span>
          )}
        </div>
        <div style={{ color: "var(--fg-3)", fontSize: 12.5, marginTop: 3, lineHeight: 1.45 }}>{desc}</div>
      </div>
      <div style={{ fontFamily: "var(--font-mono)", fontSize: 14, color: "var(--positive)", whiteSpace: "nowrap", paddingTop: 1 }}>
        +<Coin /> {fmtCoins(amount)}
      </div>
    </div>
  );
}

function EarnTab() {
  const rules = useEconomyRules();
  if (rules.isLoading) return <Empty>loading…</Empty>;
  const r = rules.data;
  if (!r) return <Empty>couldn't load economy rules.</Empty>;
  if (!r.enabled) return <Note>The skin economy is currently disabled — no balance is credited.</Note>;

  const rows = [
    r.starter_balance > 0 && {
      label: "Starter bonus",
      desc: "A one-time grant the first time you sign in.",
      amount: r.starter_balance,
      badge: "once",
    },
    r.win_payout > 0 && {
      label: "Match win",
      desc: "Credited to both players on the winning inhouse team.",
      amount: r.win_payout,
    },
    r.draw_payout > 0 && {
      label: "Match draw",
      desc: "Credited to everyone when an inhouse match ends level.",
      amount: r.draw_payout,
    },
    r.crown_payout > 0 && {
      label: "Crown 👑",
      desc: "Most MVP votes in a match — paid once the award settles.",
      amount: r.crown_payout,
    },
    r.clown_payout > 0 && {
      label: "Clown 🤡",
      desc: "Most clown votes in a match — paid once the award settles.",
      amount: r.clown_payout,
    },
    r.vote_payout > 0 && {
      label: "Cast a vote",
      desc: "Vote for the crown / clown in a match you played — once per match.",
      amount: r.vote_payout,
    },
  ].filter(Boolean);

  const sellPct = Math.round(r.sell_ratio * 100);

  return (
    <div style={{ maxWidth: 620 }}>
      <Note>
        Balance is play money — it only unlocks cosmetic skins for the inhouse server (never Premier) and has
        no real-world value. You earn it by playing inhouse matches.
      </Note>
      <div>
        {rows.map((row) => (
          <EarnRow key={row.label} {...row} />
        ))}
      </div>
      <div style={{ fontSize: 12.5, color: "var(--fg-3)", lineHeight: 1.55, marginTop: 16 }}>
        <strong style={{ color: "var(--fg-2)" }}>Selling.</strong> Selling a skin returns{" "}
        {sellPct === 100 ? "its full market price" : `${sellPct}% of its market price`} to your wallet.
        <br />
        <strong style={{ color: "var(--fg-2)" }}>Spending.</strong> Opening a case and gambling an upgrade
        both spend balance.
      </div>
    </div>
  );
}

// ---------- upgrade ----------

function UpgradeTab({ steamId }) {
  const inv = useInventory(steamId);
  const upgrade = useUpgradeSkin(steamId);
  const [stakeId, setStakeId] = useState(null);
  const [targetId, setTargetId] = useState(null);
  const [targetCat, setTargetCat] = useState(null); // picked target's catalog row; kept in state so it survives target-list refetches
  const [targetWear, setTargetWear] = useState(null); // chosen target condition (FN..BS)
  const [multTarget, setMultTarget] = useState(null); // quick-pick multiplier awaiting target resolution
  const [activeMult, setActiveMult] = useState(null); // quick multiplier currently applied (for button highlight)
  const [angle, setAngle] = useState(0);
  const [spinning, setSpinning] = useState(false);
  const [pending, setPending] = useState(null);
  const [result, setResult] = useState(null);
  const [staked, setStaked] = useState(null); // snapshot so the spin survives the stake leaving inventory
  const [stakeQ, setStakeQ] = useState("");
  const [stakeUnequippedOnly, setStakeUnequippedOnly] = useState(false);
  const [targetQ, setTargetQ] = useState("");
  const [minP, setMinP] = useState(""); // target price filter, in dollars
  const [maxP, setMaxP] = useState("");

  const owned = inv.data?.skins ?? [];
  const stake = owned.find((s) => s.id === stakeId);
  const stakeView = stake ?? staked;

  // Debounce the target search so we don't refetch on every keystroke.
  const [targetQDebounced, setTargetQDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTargetQDebounced(targetQ.trim()), 250);
    return () => clearTimeout(t);
  }, [targetQ]);

  // Upgrade targets are filtered server-side (name + price) and returned
  // cheapest-first, so the entire catalog is searchable — not just a fixed
  // first page. Only fetch once a stake is chosen (it sets the price floor).
  const loP = minP === "" ? null : Math.round(Number(minP) * 100);
  const hiP = maxP === "" ? null : Math.round(Number(maxP) * 100);
  const catalog = useSkinCatalog(
    {
      q: targetQDebounced || undefined,
      min_price: Math.max((stake?.price ?? 0) + 1, loP ?? 0),
      max_price: hiP ?? undefined,
      limit: 60,
    },
    { enabled: !!stake },
  );

  // A quick-multiplier click resolves to the single cheapest catalog skin
  // priced at-or-above stake × N. Fetching with min_price = want (the catalog
  // is cheapest-first) lands exactly that nearest target with no list-window
  // bias. pickMultiple floors the visible picker at the same want, so this
  // selection is just the grid's first row. The effect below applies it.
  const multWant = multTarget && stake ? Math.round(stake.price * multTarget) : 0;
  const multCatalog = useSkinCatalog(
    { min_price: multWant, limit: 1 },
    { enabled: !!stake && multWant > 0 },
  );

  const ownedShown = useMemo(() => {
    const q = stakeQ.trim().toLowerCase();
    return owned.filter(
      (s) =>
        (!q || s.catalog.display_name.toLowerCase().includes(q)) &&
        (!stakeUnequippedOnly || !s.equipped),
    );
  }, [owned, stakeQ, stakeUnequippedOnly]);

  // Conditions you can target for the picked skin: each priced wear bucket worth
  // more than the stake. Better float ⇒ pricier ⇒ longer odds. The shown chance
  // mirrors the backend formula (≈ stake ÷ target, capped at 90%).
  const wearOptions = useMemo(() => {
    const wp = targetCat?.wear_prices ?? {};
    const base = stake?.price ?? 0;
    return WEAR_ORDER.filter((b) => wp[b] != null && wp[b] > base).map((b) => ({
      bucket: b,
      price: wp[b],
      chance: base > 0 ? Math.min(0.9, base / wp[b]) : 0,
    }));
  }, [targetCat, stake]);

  // Price/condition tag for the target preview tile: the chosen wear, else the
  // reference (FT) value.
  const targetPrice = targetWear && targetCat ? (targetCat.wear_prices?.[targetWear] ?? targetCat.price) : targetCat?.price;

  // The server already applied the stake floor, name, and price-range filters
  // and ordered cheapest-first; just guard on having a stake selected.
  const targets = stake ? (catalog.data ?? []) : [];

  const odds = useUpgradeOdds(steamId, stakeId ?? undefined, targetId ?? undefined, targetWear ?? undefined);
  const probability = odds.data?.probability ?? 0;

  // Settled result drives the outcome coloring of the ring (green win / red
  // loss). Null while idle or mid-spin so the wheel shows neutral odds.
  const outcome = result && !spinning ? (result.succeeded ? "win" : "loss") : null;
  // Once settled, pin the arc/center to the attempt's own probability — the
  // live odds query refetches (and may error) after a losing stake leaves the
  // inventory, which would otherwise blank the arc.
  const ringProbability = outcome ? (result.probability ?? probability) : probability;

  // Resolve a quick-multiplier click: once the at-or-above-want fetch lands,
  // apply the nearest target at its reference price (free wear roll) so the
  // realized multiplier ≈ N. Empty ⇒ nothing in the catalog is that pricey.
  useEffect(() => {
    if (!multTarget || !stake || multCatalog.isFetching) return;
    const best = multCatalog.data?.[0];
    const m = multTarget;
    setMultTarget(null);
    if (!best) {
      setActiveMult(null);
      return;
    }
    setTargetId(best.id);
    setTargetCat(best);
    setTargetWear(null);
    setResult(null);
    setActiveMult(m);
  }, [multTarget, multCatalog.data, multCatalog.isFetching, stake]);

  // Only short-circuit to the empty CTA when there's truly nothing going on —
  // NOT mid-spin or while a result is showing (losing your last skin empties
  // the inventory but we still want to play out the spin + reveal).
  if (!inv.isLoading && owned.length === 0 && !spinning && !result) {
    return (
      <EmptyCTA to="/skins?tab=cases" cta="open a case">
        you need a skin to stake before you can upgrade — open a case first.
      </EmptyCTA>
    );
  }

  const onUpgrade = async () => {
    setResult(null);
    setStaked(stake); // keep it on screen after it leaves inventory
    const r = await upgrade.mutateAsync({
      stakePlayerSkinId: stakeId,
      targetCatalogId: targetId,
      targetWear: targetWear ?? undefined,
    });
    setPending(r);
    setSpinning(true);
    // Spin ~6 full turns then land at roll×360 (inside the win arc iff won).
    setAngle((a) => Math.floor(a / 360) * 360 + 360 * 6 + r.roll * 360);
  };

  const onSettle = () => {
    setSpinning(false);
    setResult(pending);
  };

  const selectStake = (id) => {
    if (spinning) return;
    setStakeId((cur) => (cur === id ? null : id));
    setTargetId(null);
    setTargetCat(null);
    setTargetWear(null);
    setMultTarget(null);
    setActiveMult(null);
    setResult(null);
    setStaked(null);
  };

  // Quick-pick: floor the visible "upgrade to" picker at stake × N (clearing a
  // stale max / search so the grid's cheapest entry matches the auto-selected
  // target) and defer to the at-or-above-want fetch above to land that target.
  const pickMultiple = (m) => {
    if (spinning || !stake) return;
    setResult(null);
    setMinP((Math.round(stake.price * m) / 100).toFixed(2));
    setMaxP("");
    setTargetQ("");
    setMultTarget(m);
  };

  // Pick a target + default its condition to the cheapest valid bucket (best
  // odds); null means the reference (FT) price + a free wear roll.
  const selectTarget = (c) => {
    if (spinning) return;
    setTargetId(c.id);
    setTargetCat(c);
    setActiveMult(null);
    setResult(null);
    const wp = c.wear_prices ?? {};
    const valid = WEAR_ORDER.filter((b) => wp[b] != null && stake && wp[b] > stake.price);
    setTargetWear(valid.length ? valid[valid.length - 1] : null);
  };

  return (
    <>
      <Note>Stake an owned skin to gamble it up to a pricier one. No fee — the staked skin is the wager, gone if you lose. Chance ≈ stake price ÷ target price, so a better target float costs more and lowers your odds.</Note>

      {/* hero: stake · ring · target */}
      <div style={{ display: "flex", gap: 28, alignItems: "center", justifyContent: "center", flexWrap: "wrap", marginBottom: 30 }}>
        <FlankSlot label="stake">
          {stakeView ? (
            <SkinTile catalog={stakeView.catalog} wear={stakeView.wear} price={stakeView.price} stattrak={stakeView.stattrak} artSize={70} />
          ) : (
            <SlotPlaceholder>pick a stake</SlotPlaceholder>
          )}
        </FlankSlot>

        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 14 }}>
          <UpgradeRing probability={ringProbability} angle={angle} spinning={spinning} outcome={outcome} onSettle={onSettle}>
            {outcome ? (
              <>
                <div style={{ fontFamily: "var(--font-mono)", fontSize: 28, fontWeight: 800, lineHeight: 1, letterSpacing: "0.04em", color: outcome === "win" ? "var(--positive)" : "var(--negative)" }}>
                  {outcome === "win" ? "WON" : "LOST"}
                </div>
                <div style={{ fontFamily: "var(--font-mono)", fontSize: 13, color: "var(--fg-3)" }}>
                  {(ringProbability * 100).toFixed(1)}% chance
                </div>
              </>
            ) : odds.data ? (
              <>
                <div style={{ fontFamily: "var(--font-mono)", fontSize: 30, color: "var(--accent)", fontWeight: 700, lineHeight: 1 }}>
                  {(probability * 100).toFixed(1)}%
                </div>
                <div style={{ fontFamily: "var(--font-mono)", fontSize: 13, color: "var(--fg-3)" }}>{odds.data.multiplier}×</div>
              </>
            ) : (
              <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)", maxWidth: 120 }}>
                pick a stake & target
              </span>
            )}
          </UpgradeRing>

          <Button
            variant="primary"
            disabled={!stake || !targetId || spinning || upgrade.isPending || !odds.data}
            onClick={onUpgrade}
            style={{ fontSize: 15, padding: "10px 34px" }}
          >
            {spinning ? "spinning…" : "upgrade"}
          </Button>
          <div style={{ minHeight: 28, display: "flex", alignItems: "center" }}>
            {result && !spinning && (
              <span
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  fontSize: 14,
                  fontWeight: 600,
                  padding: "5px 14px",
                  borderRadius: 999,
                  color: result.succeeded ? "var(--positive)" : "var(--negative)",
                  background: result.succeeded ? "var(--positive-bg)" : "var(--negative-bg)",
                }}
              >
                {result.succeeded ? (
                  <span>🎉 won <strong>{result.granted?.catalog.display_name}</strong></span>
                ) : (
                  <span>💥 lost — stake gone.</span>
                )}
              </span>
            )}
          </div>
        </div>

        <FlankSlot label="target">
          {targetCat ? (
            <SkinTile catalog={targetCat} wear={targetWear ? WEAR_MID[targetWear] : undefined} price={targetPrice} artSize={70} />
          ) : (
            <SlotPlaceholder>pick a target</SlotPlaceholder>
          )}
        </FlankSlot>
      </div>

      {/* quick multipliers — one click lands a target priced ≈ stake × N */}
      {stake && (
        <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8, flexWrap: "wrap", marginBottom: 22 }}>
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)", textTransform: "uppercase", letterSpacing: "0.08em" }}>
            quick
          </span>
          {UPGRADE_MULTIPLIERS.map((m) => (
            <MultButton
              key={m}
              mult={m}
              active={(multTarget ?? activeMult) === m}
              disabled={spinning || multCatalog.isFetching}
              onClick={() => pickMultiple(m)}
            />
          ))}
        </div>
      )}

      {/* target condition (float) — a better float costs more and lowers the chance */}
      {targetCat && wearOptions.length > 0 && (
        <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8, flexWrap: "wrap", marginBottom: 28 }}>
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)", textTransform: "uppercase", letterSpacing: "0.08em" }}>
            float
          </span>
          {wearOptions.map(({ bucket, price, chance }) => (
            <WearOption
              key={bucket}
              bucket={bucket}
              price={price}
              chance={chance}
              active={bucket === targetWear}
              disabled={spinning}
              onClick={() => !spinning && setTargetWear(bucket)}
            />
          ))}
        </div>
      )}

      {/* searchable pickers */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24 }}>
        <Picker
          title="your skins"
          search={
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", justifyContent: "flex-end" }}>
              <FilterPill active={stakeUnequippedOnly} onClick={() => setStakeUnequippedOnly((v) => !v)}>
                unequipped
              </FilterPill>
              <SearchBox value={stakeQ} onChange={setStakeQ} placeholder="search…" width={150} />
            </div>
          }
        >
          {owned.length === 0 ? (
            <Empty>no skins to stake.</Empty>
          ) : ownedShown.length === 0 ? (
            <Empty>no match.</Empty>
          ) : (
            <Grid min={140}>
              {ownedShown.map((s) => (
                <SkinTile
                  key={s.id}
                  catalog={s.catalog}
                  wear={s.wear}
                  price={s.price}
                  stattrak={s.stattrak}
                  selected={s.id === stakeId}
                  onClick={() => selectStake(s.id)}
                  artSize={58}
                />
              ))}
            </Grid>
          )}
        </Picker>

        <Picker
          title="upgrade to"
          search={
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", justifyContent: "flex-end" }}>
              <SearchBox
                value={targetQ}
                onChange={setTargetQ}
                placeholder={stake ? "search…" : "pick a stake first"}
                width={150}
              />
              <MoneyInput value={minP} onChange={setMinP} placeholder="min $" />
              <MoneyInput value={maxP} onChange={setMaxP} placeholder="max $" />
            </div>
          }
        >
          {!stake ? (
            <Empty>pick a stake first.</Empty>
          ) : targets.length === 0 ? (
            <Empty>no skins worth more found.</Empty>
          ) : (
            <Grid min={140}>
              {targets.map((c) => (
                <SkinTile
                  key={c.id}
                  catalog={c}
                  price={c.price}
                  selected={c.id === targetId}
                  onClick={() => selectTarget(c)}
                  artSize={58}
                />
              ))}
            </Grid>
          )}
        </Picker>
      </div>
    </>
  );
}

// ---------- swap ----------

// Trade an owned skin for a cheaper catalog skin; the price difference is
// refunded to the balance. Deterministic (no gamble) — the mirror image of the
// upgrade tab: pick a stake, pick a *cheaper* target, confirm.
function SwapTab({ steamId }) {
  const inv = useInventory(steamId);
  const swap = useSwapSkin(steamId);
  const [stakeId, setStakeId] = useState(null);
  const [targetId, setTargetId] = useState(null);
  const [targetCat, setTargetCat] = useState(null);
  const [targetWear, setTargetWear] = useState(null);
  const [result, setResult] = useState(null); // { granted, credited } after a swap
  const [stakeQ, setStakeQ] = useState("");
  const [stakeUnequippedOnly, setStakeUnequippedOnly] = useState(false);
  const [targetQ, setTargetQ] = useState("");
  const [minP, setMinP] = useState("");
  const [maxP, setMaxP] = useState("");

  const owned = inv.data?.skins ?? [];
  const stake = owned.find((s) => s.id === stakeId);

  const [targetQDebounced, setTargetQDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTargetQDebounced(targetQ.trim()), 250);
    return () => clearTimeout(t);
  }, [targetQ]);

  // Strictly-cheaper-than-stake targets, priciest-first (closest below the
  // stake = smallest downgrade), filtered server-side by name + price.
  const loP = minP === "" ? null : Math.round(Number(minP) * 100);
  const hiP = maxP === "" ? null : Math.round(Number(maxP) * 100);
  const cap = stake ? stake.price - 1 : 0;
  const catalog = useSkinCatalog(
    {
      q: targetQDebounced || undefined,
      min_price: loP ?? 0,
      max_price: hiP != null ? Math.min(hiP, cap) : cap,
      order: "price_desc",
      exclude_stickers: true,
      limit: 60,
    },
    { enabled: !!stake },
  );

  const ownedShown = useMemo(() => {
    const q = stakeQ.trim().toLowerCase();
    return owned.filter(
      (s) =>
        (!q || s.catalog.display_name.toLowerCase().includes(q)) &&
        (!stakeUnequippedOnly || !s.equipped),
    );
  }, [owned, stakeQ, stakeUnequippedOnly]);

  // Conditions you can swap into: each priced wear bucket worth less than the
  // stake. A worse float is cheaper → a bigger refund.
  const wearOptions = useMemo(() => {
    const wp = targetCat?.wear_prices ?? {};
    const base = stake?.price ?? 0;
    return WEAR_ORDER.filter((b) => wp[b] != null && wp[b] < base).map((b) => ({
      bucket: b,
      price: wp[b],
      refund: base - wp[b],
    }));
  }, [targetCat, stake]);

  const targetPrice =
    targetWear && targetCat ? (targetCat.wear_prices?.[targetWear] ?? targetCat.price) : targetCat?.price;
  const refund = stake && targetPrice != null ? stake.price - targetPrice : null;
  const canSwap = !!stake && !!targetId && refund != null && refund > 0 && !swap.isPending;

  const targets = stake ? (catalog.data ?? []) : [];

  if (!inv.isLoading && owned.length === 0 && !result) {
    return (
      <EmptyCTA to="/skins?tab=cases" cta="open a case">
        you need a skin before you can swap — open a case first.
      </EmptyCTA>
    );
  }

  const onSwap = async () => {
    const r = await swap.mutateAsync({
      stakePlayerSkinId: stakeId,
      targetCatalogId: targetId,
      targetWear: targetWear ?? undefined,
    });
    setResult(r);
    setStakeId(null);
    setTargetId(null);
    setTargetCat(null);
    setTargetWear(null);
  };

  const selectStake = (id) => {
    setStakeId((cur) => (cur === id ? null : id));
    setTargetId(null);
    setTargetCat(null);
    setTargetWear(null);
    setResult(null);
  };

  // Pick a target + default its condition to the priciest valid bucket (closest
  // below the stake = best skin received); null means the reference (FT) price.
  const selectTarget = (c) => {
    setTargetId(c.id);
    setTargetCat(c);
    setResult(null);
    const wp = c.wear_prices ?? {};
    const valid = WEAR_ORDER.filter((b) => wp[b] != null && stake && wp[b] < stake.price);
    setTargetWear(valid.length ? valid[0] : null);
  };

  return (
    <>
      <Note>Trade an owned skin for any cheaper one. No gamble — the price difference is refunded to your balance instantly.</Note>

      {/* hero: stake · refund · target */}
      <div style={{ display: "flex", gap: 28, alignItems: "center", justifyContent: "center", flexWrap: "wrap", marginBottom: 30 }}>
        <FlankSlot label="swap away">
          {stake ? (
            <SkinTile catalog={stake.catalog} wear={stake.wear} price={stake.price} stattrak={stake.stattrak} artSize={70} />
          ) : (
            <SlotPlaceholder>pick a skin</SlotPlaceholder>
          )}
        </FlankSlot>

        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 14, minWidth: 150 }}>
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 4,
              minWidth: 130,
              padding: "16px 20px",
              border: "1px solid " + (refund != null && refund > 0 ? "var(--accent)" : "var(--border)"),
              borderRadius: "var(--radius-md)",
            }}
          >
            <div style={{ fontFamily: "var(--font-mono)", fontSize: 10, color: "var(--fg-3)", textTransform: "uppercase", letterSpacing: "0.08em" }}>
              refund
            </div>
            {refund != null && refund > 0 ? (
              <div style={{ fontFamily: "var(--font-mono)", fontSize: 26, color: "var(--accent)", fontWeight: 700, lineHeight: 1 }}>
                +<Coin size={16} /> {fmtCoins(refund)}
              </div>
            ) : (
              <div style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--fg-3)", maxWidth: 110, textAlign: "center" }}>
                pick a cheaper target
              </div>
            )}
          </div>

          <Button
            variant="primary"
            disabled={!canSwap}
            onClick={onSwap}
            style={{ fontSize: 15, padding: "10px 34px" }}
          >
            {swap.isPending ? "swapping…" : "swap"}
          </Button>
          <div style={{ minHeight: 20, fontSize: 14, color: result ? "var(--accent)" : "var(--fg-3)" }}>
            {result && (
              <span>
                🔁 swapped for <strong>{result.granted?.catalog.display_name}</strong> · +<Coin /> {fmtCoins(result.credited)}
              </span>
            )}
          </div>
        </div>

        <FlankSlot label="swap for">
          {targetCat ? (
            <SkinTile catalog={targetCat} wear={targetWear ? WEAR_MID[targetWear] : undefined} price={targetPrice} artSize={70} />
          ) : (
            <SlotPlaceholder>pick a target</SlotPlaceholder>
          )}
        </FlankSlot>
      </div>

      {/* target condition (float) — a worse float is cheaper and refunds more */}
      {targetCat && wearOptions.length > 0 && (
        <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8, flexWrap: "wrap", marginBottom: 28 }}>
          <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)", textTransform: "uppercase", letterSpacing: "0.08em" }}>
            float
          </span>
          {wearOptions.map(({ bucket, price, refund: r }) => (
            <SwapWearOption
              key={bucket}
              bucket={bucket}
              price={price}
              refund={r}
              active={bucket === targetWear}
              onClick={() => setTargetWear(bucket)}
            />
          ))}
        </div>
      )}

      {/* searchable pickers */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24 }}>
        <Picker
          title="your skins"
          search={
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", justifyContent: "flex-end" }}>
              <FilterPill active={stakeUnequippedOnly} onClick={() => setStakeUnequippedOnly((v) => !v)}>
                unequipped
              </FilterPill>
              <SearchBox value={stakeQ} onChange={setStakeQ} placeholder="search…" width={150} />
            </div>
          }
        >
          {owned.length === 0 ? (
            <Empty>no skins to swap.</Empty>
          ) : ownedShown.length === 0 ? (
            <Empty>no match.</Empty>
          ) : (
            <Grid min={140}>
              {ownedShown.map((s) => (
                <SkinTile
                  key={s.id}
                  catalog={s.catalog}
                  wear={s.wear}
                  price={s.price}
                  stattrak={s.stattrak}
                  selected={s.id === stakeId}
                  onClick={() => selectStake(s.id)}
                  artSize={58}
                />
              ))}
            </Grid>
          )}
        </Picker>

        <Picker
          title="swap for"
          search={
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", justifyContent: "flex-end" }}>
              <SearchBox
                value={targetQ}
                onChange={setTargetQ}
                placeholder={stake ? "search…" : "pick a skin first"}
                width={150}
              />
              <MoneyInput value={minP} onChange={setMinP} placeholder="min $" />
              <MoneyInput value={maxP} onChange={setMaxP} placeholder="max $" />
            </div>
          }
        >
          {!stake ? (
            <Empty>pick a skin to swap away first.</Empty>
          ) : targets.length === 0 ? (
            <Empty>no cheaper skins found.</Empty>
          ) : (
            <Grid min={140}>
              {targets.map((c) => (
                <SkinTile
                  key={c.id}
                  catalog={c}
                  price={c.price}
                  selected={c.id === targetId}
                  onClick={() => selectTarget(c)}
                  artSize={58}
                />
              ))}
            </Grid>
          )}
        </Picker>
      </div>
    </>
  );
}

function SwapWearOption({ bucket, price, refund, active, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={WEAR_LABEL[bucket]}
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 2,
        minWidth: 80,
        padding: "6px 10px",
        borderRadius: "var(--radius-sm)",
        border: "1px solid " + (active ? "var(--accent)" : "var(--border)"),
        background: active ? "color-mix(in oklab, var(--accent) 14%, transparent)" : "transparent",
        cursor: "pointer",
        fontFamily: "var(--font-mono)",
        transition: "all var(--dur-fast) var(--ease-out)",
      }}
    >
      <span style={{ fontSize: 12, fontWeight: 600, color: active ? "var(--accent)" : "var(--fg-1)" }}>{bucket}</span>
      <span style={{ fontSize: 11, color: "var(--fg-2)" }}>
        <Coin size={10} /> {fmtCoins(price)}
      </span>
      <span style={{ fontSize: 10.5, color: "var(--accent)" }}>+{fmtCoins(refund)}</span>
    </button>
  );
}

function MultButton({ mult, active, disabled, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      style={{
        minWidth: 56,
        padding: "7px 16px",
        borderRadius: "var(--radius-sm)",
        border: "1px solid " + (active ? "var(--accent)" : "var(--border)"),
        background: active ? "color-mix(in oklab, var(--accent) 14%, transparent)" : "transparent",
        color: active ? "var(--accent)" : "var(--fg-1)",
        cursor: disabled ? "not-allowed" : "pointer",
        opacity: disabled ? 0.5 : 1,
        fontFamily: "var(--font-mono)",
        fontSize: 13,
        fontWeight: 600,
        transition: "all var(--dur-fast) var(--ease-out)",
      }}
    >
      {mult}×
    </button>
  );
}

function WearOption({ bucket, price, chance, active, disabled, onClick }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={WEAR_LABEL[bucket]}
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 2,
        minWidth: 80,
        padding: "6px 10px",
        borderRadius: "var(--radius-sm)",
        border: "1px solid " + (active ? "var(--accent)" : "var(--border)"),
        background: active ? "color-mix(in oklab, var(--accent) 14%, transparent)" : "transparent",
        cursor: disabled ? "not-allowed" : "pointer",
        fontFamily: "var(--font-mono)",
        transition: "all var(--dur-fast) var(--ease-out)",
      }}
    >
      <span style={{ fontSize: 12, fontWeight: 600, color: active ? "var(--accent)" : "var(--fg-1)" }}>{bucket}</span>
      <span style={{ fontSize: 11, color: "var(--fg-2)" }}>
        <Coin size={10} /> {fmtCoins(price)}
      </span>
      <span style={{ fontSize: 10.5, color: "var(--fg-3)" }}>{(chance * 100).toFixed(1)}%</span>
    </button>
  );
}

function FlankSlot({ label, children }) {
  return (
    <div style={{ width: 180, display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--fg-3)", textTransform: "uppercase", letterSpacing: "0.08em", textAlign: "center" }}>
        {label}
      </div>
      {children}
    </div>
  );
}

function SlotPlaceholder({ children }) {
  return (
    <div
      style={{
        height: 170,
        border: "1px dashed var(--border)",
        borderRadius: "var(--radius-md)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        color: "var(--fg-3)",
        fontFamily: "var(--font-mono)",
        fontSize: 12,
      }}
    >
      {children}
    </div>
  );
}

function Picker({ title, search, children }) {
  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, marginBottom: 10 }}>
        <h3 style={{ fontSize: 13, color: "var(--fg-2)", margin: 0 }}>{title}</h3>
        {search}
      </div>
      <div style={{ maxHeight: 420, overflowY: "auto", paddingRight: 4 }}>{children}</div>
    </div>
  );
}
