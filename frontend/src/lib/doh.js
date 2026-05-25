// DNS-over-HTTPS host resolution for the lobby "join" deep link.
//
// Steam's `steam://connect/HOST:PORT` protocol handler accepts only an IP
// literal — a hostname silently no-ops. The in-game `connect HOST:PORT`
// console command resolves DNS itself (so the copyable string is fine as a
// domain), but the one-click deep link needs a raw IP. We resolve client-side
// via DoH so a GeoDNS name yields the IP nearest the *player's* resolver
// rather than nearest our server (the reason we resolve here and not on the
// backend).

const IPV4 = /^(?:\d{1,3}\.){3}\d{1,3}$/;

// Public DoH JSON endpoints (the application/dns-json form). Both send CORS
// headers for browser fetches and follow CNAME chains, returning the final A
// record in `Answer`. Tried in order; first IP wins.
const RESOLVERS = ["https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"];

async function queryA(resolver, host) {
  const url = `${resolver}?name=${encodeURIComponent(host)}&type=A`;
  const res = await fetch(url, { headers: { accept: "application/dns-json" } });
  if (!res.ok) return null;
  const data = await res.json();
  // type 1 == A record; skip CNAME (5) and anything non-IPv4.
  const answer = (data.Answer || []).find((a) => a.type === 1 && IPV4.test(a.data));
  return answer ? answer.data : null;
}

// Resolve `host` to an IPv4 string, or null if it can't be resolved. A host
// that is already an IP literal is returned unchanged (no network call).
export async function resolveHostToIp(host) {
  if (!host || IPV4.test(host)) return host || null;
  for (const resolver of RESOLVERS) {
    try {
      const ip = await queryA(resolver, host);
      if (ip) return ip;
    } catch {
      /* resolver unreachable / CORS / parse error — try the next one */
    }
  }
  return null;
}
