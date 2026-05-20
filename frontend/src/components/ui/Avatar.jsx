// Avatar — Steam profile image when we have one, otherwise a gradient
// initials tile in one of five brand-friendly colorways. The colorway is
// derived deterministically from the steam_id so the same player always
// gets the same fallback tile.

const GRADIENTS = [
  "linear-gradient(135deg, #FF7A1A, #6e2b03)",
  "linear-gradient(135deg, #5AA9FF, #15355E)",
  "linear-gradient(135deg, #34D17C, #134E2C)",
  "linear-gradient(135deg, #7A7A85, #2A2A33)",
  "linear-gradient(135deg, #F25555, #4E1818)",
];

function pickGradient(seed) {
  if (!seed) return GRADIENTS[3];
  let h = 0;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) | 0;
  return GRADIENTS[Math.abs(h) % GRADIENTS.length];
}

function initials(name) {
  if (!name) return "?";
  const cleaned = name.trim();
  return cleaned.slice(0, cleaned.length > 2 ? 2 : 1).toUpperCase();
}

export function Avatar({ player, size = 36, style }) {
  // Steam square; keep just a hair of corner so it doesn't read as a sticker.
  const radius = size >= 56 ? 4 : size >= 32 ? 3 : 2;
  const name = player?.display_name || player?.alias || player?.name;
  const seed = player?.steam_id || player?.id || name;
  const url = player?.avatar_url;
  const common = {
    width: size,
    height: size,
    borderRadius: radius,
    flexShrink: 0,
    objectFit: "cover",
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    ...style,
  };
  if (url) {
    return <img src={url} alt="" style={common} />;
  }
  return (
    <div
      style={{
        ...common,
        background: pickGradient(String(seed ?? "")),
        color: "var(--on-accent)",
        fontWeight: 600,
        fontSize: Math.max(10, size * 0.36),
        fontFamily: "var(--font-sans)",
        letterSpacing: 0,
      }}
    >
      {initials(name)}
    </div>
  );
}
