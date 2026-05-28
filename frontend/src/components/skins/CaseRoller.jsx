// CS2-style case-opening reel: a horizontal strip of items scrolls and
// decelerates onto the won skin under a center marker. The winner is decided
// server-side (the open response); this is pure theatre built around it.

import { useLayoutEffect, useRef, useState } from "react";

import { SkinArt } from "./SkinTile.jsx";
import { tierColor } from "../../lib/tiers.js";

const STRIDE = 128; // card width + gap
const CARD_W = 120;
const REEL_LEN = 56;
const LANDING = 50; // won item index in the reel

// The reel is theatre: it over-shows rares for the dopamine (far more than the
// real ~0.3% knife odds) but still keeps commons the plurality so it reads as
// a case rather than a wall of knives. Per-tier repetition weights the filler;
// the cards flanking the winner are forced to the rarest items so a knife
// whooshes by right as it lands on whatever you actually got.
const _TIER_REPS = { 1: 8, 2: 7, 3: 7, 4: 6, 5: 5, 6: 5, 7: 5 };

function buildReel(items, wonCatalog) {
  const cats = items.map((it) => it.catalog);
  const showcase = [];
  for (const cat of cats) {
    const reps = _TIER_REPS[cat.tier] ?? 6;
    for (let i = 0; i < reps; i++) showcase.push(cat);
  }
  const pick = (pool) => pool[Math.floor(Math.random() * pool.length)] ?? wonCatalog;

  const topTier = Math.max(...cats.map((c) => c.tier), wonCatalog.tier);
  const rarePool = cats.filter((c) => c.tier >= topTier - 1);

  const reel = [];
  for (let i = 0; i < REEL_LEN; i++) reel.push(pick(showcase));
  reel[LANDING] = wonCatalog;
  // Near-miss bait: the rarest items flank the result.
  for (const i of [LANDING - 1, LANDING + 1, LANDING + 2]) {
    if (i >= 0 && i < REEL_LEN) reel[i] = pick(rarePool);
  }
  return reel;
}

export function CaseRoller({ items, won, onDone }) {
  const viewportRef = useRef(null);
  const [reel] = useState(() => buildReel(items, won.catalog));
  const [offset, setOffset] = useState(0);
  const [rolling, setRolling] = useState(false);

  useLayoutEffect(() => {
    const vw = viewportRef.current?.clientWidth ?? 600;
    // Land the winning card under the centre marker, with a little jitter so
    // it doesn't stop dead-centre every time.
    const jitter = (Math.random() - 0.5) * (CARD_W * 0.6);
    const target = -(LANDING * STRIDE) + vw / 2 - CARD_W / 2 + jitter;
    // Paint the start frame, then kick the transition on the next frame.
    const id = requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        setRolling(true);
        setOffset(target);
      });
    });
    return () => cancelAnimationFrame(id);
  }, []);

  return (
    <div
      ref={viewportRef}
      style={{
        position: "relative",
        overflow: "hidden",
        width: "100%",
        height: 150,
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-md)",
        background: "var(--surface-0, var(--bg))",
      }}
    >
      {/* centre marker */}
      <div
        style={{
          position: "absolute",
          left: "50%",
          top: 0,
          bottom: 0,
          width: 2,
          background: "var(--accent)",
          transform: "translateX(-1px)",
          zIndex: 2,
          boxShadow: "0 0 10px var(--accent)",
        }}
      />
      <div
        onTransitionEnd={() => rolling && onDone?.()}
        style={{
          display: "flex",
          gap: 8,
          padding: "12px 0",
          height: "100%",
          alignItems: "center",
          transform: `translateX(${offset}px)`,
          transition: rolling
            ? "transform 5.4s cubic-bezier(0.13, 0.83, 0.16, 1)"
            : "none",
          willChange: "transform",
        }}
      >
        {reel.map((cat, i) => (
          <div
            key={i}
            style={{
              flex: "0 0 auto",
              width: CARD_W,
              height: 118,
              borderRadius: "var(--radius-sm)",
              border: "1px solid var(--border)",
              borderBottom: `3px solid ${tierColor(cat.tier)}`,
              background: `radial-gradient(120% 80% at 50% 120%, color-mix(in oklab, ${tierColor(cat.tier)} 42%, transparent) 0%, var(--surface-1) 62%)`,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <SkinArt catalog={cat} size={72} />
          </div>
        ))}
      </div>
    </div>
  );
}
