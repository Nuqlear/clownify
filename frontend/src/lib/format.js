// Lightweight formatters used across the UI. Keep these pure and dependency-free
// so they can be unit-tested without a DOM.

export function fmtNumber(n, digits = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return Number(n).toFixed(digits);
}

export function fmtPercent(n, digits = 1) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${Number(n).toFixed(digits)}%`;
}

export function fmtInt(n) {
  if (n === null || n === undefined) return "—";
  return Number(n).toLocaleString();
}

// Virtual currency is stored in integer USD cents; show it as X.XX.
export function fmtCoins(cents) {
  if (cents === null || cents === undefined || Number.isNaN(cents)) return "—";
  return (Number(cents) / 100).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

const RELATIVE_FMT = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

export function fmtRelativeTime(iso) {
  if (!iso) return "—";
  const then = new Date(iso).getTime();
  const diff = (then - Date.now()) / 1000;
  const abs = Math.abs(diff);
  if (abs < 60)         return RELATIVE_FMT.format(Math.round(diff), "second");
  if (abs < 60 * 60)    return RELATIVE_FMT.format(Math.round(diff / 60), "minute");
  if (abs < 60 * 60 * 24) return RELATIVE_FMT.format(Math.round(diff / 3600), "hour");
  if (abs < 60 * 60 * 24 * 30) return RELATIVE_FMT.format(Math.round(diff / 86400), "day");
  if (abs < 60 * 60 * 24 * 365) return RELATIVE_FMT.format(Math.round(diff / 2592000), "month");
  return RELATIVE_FMT.format(Math.round(diff / 31536000), "year");
}

const DT_FMT = new Intl.DateTimeFormat("en", {
  year: "numeric",
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export function fmtDateTime(iso) {
  if (!iso) return "—";
  return DT_FMT.format(new Date(iso));
}

export function fmtDuration(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  const s = Math.round(seconds);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

// Primary display name. Steam handle first (that's what people search by),
// alias only as a fallback when the Steam name is missing. The alias — when
// set alongside a Steam name — is rendered as a small "[name]" tag by each
// consumer that has room for it.
export function displayName(player) {
  return player.display_name || player.alias || `Steam ${player.steam_id}`;
}

// Returns the alias string only when there's also a Steam display_name. This
// is what callers render as `[alias]` next to the primary name; if there's no
// Steam name, the alias IS the primary name and we don't want to repeat it.
export function aliasTag(player) {
  if (player.display_name && player.alias && player.alias !== player.display_name) {
    return player.alias;
  }
  return null;
}

// Premier 5-char-by-5-char share code, alphabet mixes upper + lower case
// letters. Mandatory: no `.upper()` / `.toLowerCase()` anywhere — case is
// significant (see CLAUDE.md).
const SHARE_CODE_RE = /^CSGO(-[A-Za-z0-9]{5}){5}$/;

export function isValidShareCode(s) {
  return SHARE_CODE_RE.test(s);
}

// Premier auth code: AAAA-BBBBB-CCCC (4 / 5 / 4). Letters + digits.
const AUTH_CODE_RE = /^[A-Z0-9]{4}-[A-Z0-9]{5}-[A-Z0-9]{4}$/;

export function isValidAuthCode(s) {
  return AUTH_CODE_RE.test(s);
}

// Match outcome from one player's perspective using match_players.team_score
// + final_score_t + final_score_ct. Returns "win" | "loss" | "tie" | null.
export function matchOutcome(teamScore, finalScoreT, finalScoreCt) {
  if (teamScore == null || finalScoreT == null || finalScoreCt == null) return null;
  const opp = finalScoreT + finalScoreCt - teamScore;
  if (teamScore > opp) return "win";
  if (teamScore < opp) return "loss";
  return "tie";
}
