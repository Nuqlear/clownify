// Head-to-head — pick a friend + an opponent (constrained to the opposite
// side), see kills + damage + util breakdown in each direction.
//
// All numbers come from match.duels which the backend pre-aggregates per
// (attacker, victim). No extra fetches.

import { useMemo } from "react";
import { Card } from "../../components/ui/Card.jsx";
import { Icon } from "../../components/ui/Icon.jsx";
import { SideIcon } from "../../components/ui/SideIcon.jsx";
import { TagIcon, WeaponIcon } from "../../components/ui/WeaponIcon.jsx";
import { SinglePlayerPicker } from "../../components/SinglePlayerPicker.jsx";
import { displayName } from "../../lib/format.js";
import { weaponMeta } from "../../lib/weapons.js";
import { useQueryState } from "../../lib/useQueryState.js";

const CATEGORY_ORDER = [
  { key: "sniper",     label: "snipers",    sample: "awp" },
  { key: "rifle",      label: "rifles",     sample: "ak47" },
  { key: "smg",        label: "SMGs",       sample: "mp9" },
  { key: "shotgun",    label: "shotguns",   sample: "nova" },
  { key: "machinegun", label: "machine guns", sample: "m249" },
  { key: "pistol",     label: "pistols",    sample: "deagle" },
  { key: "nade",       label: "grenades",   sample: "hegrenade" },
  { key: "knife",      label: "knife",      sample: "knife" },
  { key: "taser",      label: "taser",      sample: "taser" },
];

export function Head({ match }) {
  const players = match.players ?? [];

  // Default selection: first friend (or first T-side player) vs the
  // opposite-side player they had the heaviest duel against.
  const defaults = useMemo(() => {
    const friend = players.find((p) => p.is_friend) ?? players[0];
    if (!friend) return { a: null, b: null };
    const oppSide = friend.side_start === "T" ? "CT" : friend.side_start === "CT" ? "T" : null;
    const opponents = players.filter((p) => p.steam_id !== friend.steam_id && (!oppSide || p.side_start === oppSide));
    const opponentIds = new Set(opponents.map((p) => p.steam_id));
    const heaviest = (match.duels ?? [])
      .filter((d) => d.attacker_steam_id === friend.steam_id && opponentIds.has(d.victim_steam_id))
      .sort((x, y) => (y.kills - x.kills) || (y.damage - x.damage))[0];
    const b = heaviest ? heaviest.victim_steam_id : (opponents[0]?.steam_id ?? null);
    return { a: friend.steam_id, b };
  }, [players, match.duels]);

  // URL-backed picks. Defaults are data-dependent (computed from the match
  // payload) so we don't strip them from the URL — once the user picks, the
  // choice is always explicit in the URL. If the URL value is missing OR
  // points at a player not in this match (stale share link from a different
  // match), fall back to the computed default.
  const [aRaw, setAParam] = useQueryState("h_a", null);
  const [bRaw, setBParam] = useQueryState("h_b", null);
  const validIds = useMemo(() => new Set(players.map((p) => p.steam_id)), [players]);
  const a = aRaw && validIds.has(aRaw) ? aRaw : defaults.a;
  const b = bRaw && validIds.has(bRaw) ? bRaw : defaults.b;
  const setA = setAParam;
  const setB = setBParam;

  const playerA = players.find((p) => p.steam_id === a);
  const playerB = players.find((p) => p.steam_id === b);

  // Constrain the right picker to opponents of A (other side). If A flips
  // and the current B becomes a teammate, snap B to the heaviest opponent.
  const oppositesOfA = useMemo(() => {
    if (!playerA) return players;
    const oppSide = playerA.side_start === "T" ? "CT" : playerA.side_start === "CT" ? "T" : null;
    return players.filter((p) => {
      if (p.steam_id === playerA.steam_id) return false;
      if (!oppSide) return true;
      return p.side_start === oppSide;
    });
  }, [players, playerA]);

  // Same constraint for picker A: never offer the currently-selected B as a
  // self-target. (Filters duplicates from the friend list.)
  const choicesForA = useMemo(() => players.filter((p) => p.steam_id !== b), [players, b]);

  const handlePickA = (id) => {
    setA(id);
    const aPlayer = players.find((p) => p.steam_id === id);
    const oppSide = aPlayer?.side_start === "T" ? "CT" : aPlayer?.side_start === "CT" ? "T" : null;
    if (oppSide && playerB && playerB.side_start !== oppSide) {
      // Snap B to first opposite-side player.
      const newB = players.find((p) => p.steam_id !== id && p.side_start === oppSide);
      if (newB) setB(newB.steam_id);
    }
  };

  if (!playerA || !playerB) {
    return (
      <Card>
        <div style={{ color: "var(--fg-3)", fontFamily: "var(--font-mono)", fontSize: 12 }}>
          need players from both sides to compare
        </div>
      </Card>
    );
  }

  const aVsB = findDuel(match.duels, a, b);
  const bVsA = findDuel(match.duels, b, a);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Card padded={false}>
        <HeroStrip
          players={players}
          choicesForA={choicesForA}
          choicesForB={oppositesOfA}
          a={a} b={b}
          setA={handlePickA}
          setB={setB}
          playerA={playerA}
          playerB={playerB}
          aVsB={aVsB}
          bVsA={bVsA}
        />
      </Card>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
        <DirectionCard
          icon="crosshair"
          title={`${displayName(playerA)} vs ${displayName(playerB)}`}
          duel={aVsB}
          color="var(--accent)"
        />
        <DirectionCard
          icon="crosshair"
          title={`${displayName(playerB)} vs ${displayName(playerA)}`}
          duel={bVsA}
          color="var(--negative)"
        />
      </div>

      <Card padded={false}>
        <SectionHeader icon="swords">weapon breakdown</SectionHeader>
        <WeaponBreakdownPair
          leftHeading={`kills against ${displayName(playerB)}`}
          leftWeaponKills={aVsB?.weapon_kills ?? {}}
          rightHeading={`kills against ${displayName(playerA)}`}
          rightWeaponKills={bVsA?.weapon_kills ?? {}}
        />
      </Card>
    </div>
  );
}

function HeroStrip({ players, choicesForA, choicesForB, a, b, setA, setB, playerA, playerB, aVsB, bVsA }) {
  const aKills = aVsB?.kills ?? 0;
  const bKills = bVsA?.kills ?? 0;
  const aDmg = aVsB?.damage ?? 0;
  const bDmg = bVsA?.damage ?? 0;
  const totalDmg = aDmg + bDmg;
  const aPct = totalDmg > 0 ? (aDmg / totalDmg) * 100 : 50;
  const bPct = 100 - aPct;

  return (
    <div
      style={{
        padding: "20px 24px",
        display: "grid",
        gridTemplateColumns: "minmax(220px, 1fr) auto minmax(220px, 1fr)",
        alignItems: "center",
        gap: 24,
      }}
    >
      {/* Left player + side picker */}
      <div style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: "flex-start" }}>
        <SinglePlayerPicker
          players={choicesForA}
          value={a}
          onChange={setA}
          align="left"
          size="md"
        />
      </div>

      {/* Center stat strip */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 2fr 1fr", alignItems: "center", gap: 18, minWidth: 360 }}>
        <KillNumber value={aKills} color="var(--accent)" align="right" />
        <DamageBar leftDmg={aDmg} rightDmg={bDmg} leftPct={aPct} rightPct={bPct} />
        <KillNumber value={bKills} color="var(--negative)" align="left" />
      </div>

      {/* Right player picker */}
      <div style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: "flex-end" }}>
        <SinglePlayerPicker
          players={choicesForB}
          value={b}
          onChange={setB}
          align="right"
          size="md"
        />
      </div>
    </div>
  );
}

function KillNumber({ value, color, align }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 44,
          fontWeight: 600,
          color,
          lineHeight: 1,
          letterSpacing: "-0.02em",
        }}
      >
        {value}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.1em",
        }}
      >
        kills
      </span>
    </div>
  );
}

function DamageBar({ leftDmg, rightDmg, leftPct }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, alignItems: "stretch" }}>
      <div
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 10,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.1em",
          textAlign: "center",
        }}
      >
        damage
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", fontFamily: "var(--font-mono)", fontVariantNumeric: "tabular-nums", fontSize: 14 }}>
        <span style={{ color: "var(--accent)" }}>{leftDmg}</span>
        <span style={{ color: "var(--negative)" }}>{rightDmg}</span>
      </div>
      <div
        style={{
          position: "relative",
          height: 10,
          background: "var(--surface-3)",
          borderRadius: 999,
          overflow: "hidden",
          display: "flex",
        }}
      >
        <div
          style={{
            width: `${leftPct}%`,
            background: "var(--accent)",
            transition: "width var(--dur-fast) var(--ease-out)",
          }}
        />
        <div
          style={{
            flex: 1,
            background: "var(--negative)",
            opacity: 0.65,
          }}
        />
      </div>
    </div>
  );
}

function DirectionCard({ icon, title, duel, color }) {
  const k = duel?.kills ?? 0;
  const dmg = duel?.damage ?? 0;
  const he = duel?.he_damage ?? 0;
  const mol = duel?.molotov_damage ?? 0;
  const flashes = duel?.flashes_landed ?? 0;
  const blind = duel?.blind_seconds ?? 0;

  return (
    <Card padded={false}>
      <SectionHeader icon={icon}>{title}</SectionHeader>
      <div style={{ padding: "16px 18px", display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 14 }}>
        <Stat label="kills"  value={k}   color={color} />
        <Stat label="damage" value={dmg} color={color} />
        <Stat
          label="util dmg"
          value={he + mol}
          color={color}
          hint={
            (he || mol)
              ? `${he} HE + ${mol} mol`
              : "no util damage"
          }
        />
        <Stat label="flashes landed" value={flashes} color={color} icon="flashbang" />
        <Stat label="blind delivered" value={`${blind.toFixed(1)}s`} color={color} icon="flashbang" />
        <Stat
          label="HE damage"
          value={he}
          color={color}
          icon="hegrenade"
        />
      </div>
    </Card>
  );
}

function Stat({ label, value, color, icon, hint }) {
  return (
    <div
      title={hint}
      style={{
        display: "flex",
        flexDirection: "column",
        gap: 4,
        padding: "10px 12px",
        background: "var(--surface-2)",
        borderRadius: "var(--radius-sm)",
        border: "1px solid var(--border)",
      }}
    >
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontSize: 9,
          color: "var(--fg-3)",
          textTransform: "uppercase",
          letterSpacing: "0.08em",
          display: "inline-flex",
          alignItems: "center",
          gap: 5,
        }}
      >
        {icon && (
          <span style={{ color: "var(--fg-2)", display: "inline-flex" }}>
            <WeaponIcon weapon={icon} size={11} />
          </span>
        )}
        {label}
      </span>
      <span
        style={{
          fontFamily: "var(--font-mono)",
          fontVariantNumeric: "tabular-nums",
          fontSize: 22,
          fontWeight: 600,
          color: typeof value === "number" && value === 0 ? "var(--fg-muted)" : color,
          lineHeight: 1.1,
        }}
      >
        {value}
      </span>
    </div>
  );
}

// Bucket per-weapon kills into category totals, preserving CATEGORY_ORDER and
// dropping empty buckets.
function bucketKills(weaponKills) {
  const buckets = Object.fromEntries(
    CATEGORY_ORDER.map((c) => [c.key, { count: 0, sample: c.sample }]),
  );
  for (const [weapon, count] of Object.entries(weaponKills ?? {})) {
    const cat = weaponMeta(weapon).category;
    const bucket = buckets[cat];
    if (!bucket) continue;
    bucket.count += count;
    if (!bucket.sample) bucket.sample = weapon;
  }
  return CATEGORY_ORDER
    .map((c) => ({ ...c, ...buckets[c.key] }))
    .filter((c) => c.count > 0);
}

// Both directions share one max so bar lengths are comparable across the pair —
// a single-category direction shouldn't fill 100% just because it's alone.
function WeaponBreakdownPair({ leftHeading, leftWeaponKills, rightHeading, rightWeaponKills }) {
  const left = useMemo(() => bucketKills(leftWeaponKills), [leftWeaponKills]);
  const right = useMemo(() => bucketKills(rightWeaponKills), [rightWeaponKills]);
  const max = Math.max(
    1,
    ...left.map((c) => c.count),
    ...right.map((c) => c.count),
  );

  return (
    <div
      style={{
        padding: "18px 18px 22px",
        display: "grid",
        gridTemplateColumns: "1fr 1fr",
        gap: 32,
      }}
    >
      <WeaponBreakdown
        heading={leftHeading}
        totals={left}
        max={max}
        color="var(--accent)"
        barBg="color-mix(in oklab, var(--accent) 24%, transparent)"
      />
      <WeaponBreakdown
        heading={rightHeading}
        totals={right}
        max={max}
        color="var(--negative)"
        barBg="color-mix(in oklab, var(--negative) 24%, transparent)"
      />
    </div>
  );
}

function WeaponBreakdown({ heading, totals, max, color, barBg }) {
  if (totals.length === 0) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <Subheading>{heading}</Subheading>
        <span style={{ color: "var(--fg-muted)", fontFamily: "var(--font-mono)", fontSize: 12 }}>no kills</span>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <Subheading>{heading}</Subheading>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        {totals.map((c) => {
          const pct = (c.count / max) * 100;
          return (
            <div
              key={c.key}
              style={{
                display: "grid",
                gridTemplateColumns: "52px 90px 1fr 24px",
                gap: 10,
                alignItems: "center",
              }}
            >
              <span style={{ color: color, display: "inline-flex", justifyContent: "center" }}>
                <WeaponIcon weapon={c.sample} size={18} title={c.label} />
              </span>
              <span
                style={{
                  fontFamily: "var(--font-mono)",
                  fontSize: 11,
                  color: "var(--fg-2)",
                  textTransform: "uppercase",
                  letterSpacing: "0.06em",
                }}
              >
                {c.label}
              </span>
              <div
                style={{
                  position: "relative",
                  height: 14,
                  background: "var(--surface-3)",
                  borderRadius: 999,
                  overflow: "hidden",
                }}
              >
                <div
                  style={{
                    position: "absolute",
                    left: 0, top: 0, bottom: 0,
                    width: `${pct}%`,
                    background: barBg,
                    borderLeft: `2px solid ${color}`,
                  }}
                />
              </div>
              <span
                style={{
                  fontFamily: "var(--font-mono)",
                  fontVariantNumeric: "tabular-nums",
                  fontSize: 13,
                  fontWeight: 600,
                  color,
                  textAlign: "right",
                }}
              >
                {c.count}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Subheading({ children }) {
  return (
    <span
      style={{
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        color: "var(--fg-2)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
      }}
    >
      {children}
    </span>
  );
}

function SectionHeader({ icon, children }) {
  return (
    <div
      style={{
        padding: "12px 18px",
        borderBottom: "1px solid var(--border)",
        fontFamily: "var(--font-mono)",
        fontSize: 11,
        color: "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
        display: "flex",
        alignItems: "center",
        gap: 8,
      }}
    >
      <Icon name={icon} size={12} />
      {children}
    </div>
  );
}

function findDuel(duels, attacker, victim) {
  if (!duels) return null;
  return duels.find((d) => d.attacker_steam_id === attacker && d.victim_steam_id === victim) ?? null;
}
