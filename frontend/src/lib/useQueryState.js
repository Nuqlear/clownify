// URL-backed state: pairs one query param with a React-style [value, set]
// API so filters survive refresh and copy-pasted links.
//
// Values equal to `defaultValue` are stripped from the URL — the canonical
// "default" page has no query string. Updates use `replace: true` so
// toggling filters doesn't fill the browser history.
//
// Built-in codecs cover the shapes used in the app:
//   csv         — string[]   ↔  "a,b,c"
//   csvNumbers  — number[]   ↔  "1,2,3"
//   csvSet      — Set<string>↔  "smoke,flashbang"
//   bool        — boolean    ↔  "1" (absent means false)
//   number      — number     ↔  "42"
// Default codec is identity (string ↔ string).

import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

export const codecs = {
  string: {
    parse: (raw) => raw,
    serialize: (v) => v,
    equal: (a, b) => a === b,
  },
  number: {
    parse: (raw) => {
      const n = Number(raw);
      return Number.isFinite(n) ? n : null;
    },
    serialize: (v) => String(v),
    equal: (a, b) => a === b,
  },
  bool: {
    parse: (raw) => raw === "1",
    serialize: (v) => (v ? "1" : null),
    equal: (a, b) => Boolean(a) === Boolean(b),
  },
  csv: {
    parse: (raw) => raw.split(",").map((s) => s.trim()).filter(Boolean),
    serialize: (v) => (v.length === 0 ? null : v.join(",")),
    equal: arrayEqual,
  },
  csvNumbers: {
    parse: (raw) =>
      raw
        .split(",")
        .map((s) => Number(s.trim()))
        .filter((n) => Number.isFinite(n)),
    serialize: (v) => (v.length === 0 ? null : v.join(",")),
    equal: arrayEqual,
  },
  csvSet: {
    parse: (raw) =>
      new Set(raw.split(",").map((s) => s.trim()).filter(Boolean)),
    serialize: (v) => (v.size === 0 ? null : [...v].join(",")),
    equal: (a, b) => {
      if (a.size !== b.size) return false;
      for (const x of a) if (!b.has(x)) return false;
      return true;
    },
  },
};

function arrayEqual(a, b) {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i += 1) if (a[i] !== b[i]) return false;
  return true;
}

export function useQueryState(key, defaultValue, codec = codecs.string) {
  const [search, setSearch] = useSearchParams();
  const raw = search.get(key);

  const value = useMemo(() => {
    if (raw == null) return defaultValue;
    const parsed = codec.parse(raw);
    return parsed == null ? defaultValue : parsed;
    // defaultValue is intentionally omitted from deps — callers pass fresh
    // literals each render (e.g. []), which would invalidate the memo every
    // render. The only meaningful input here is the raw URL value.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [raw, codec]);

  const setValue = useCallback(
    (next) => {
      setSearch(
        (prev) => {
          const sp = new URLSearchParams(prev);
          const serialized = codec.equal(next, defaultValue)
            ? null
            : codec.serialize(next);
          if (serialized == null) sp.delete(key);
          else sp.set(key, serialized);
          return sp;
        },
        { replace: true },
      );
      // Same rationale as above: defaultValue is a fresh literal.
      // eslint-disable-next-line react-hooks/exhaustive-deps
    },
    [key, codec, setSearch],
  );

  return [value, setValue];
}
