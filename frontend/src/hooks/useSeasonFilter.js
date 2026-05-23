// Global "season" filter — drives the topbar season selector and
// propagates to inhouse-aware list queries (feed, leaderboard, inhouse
// rating card).
//
// Persistence: localStorage only (same shape as `useMatchTypeFilter`).
// Default: the active season's id once seasons are loaded, otherwise
// `null` which means "all seasons" on the backend.
//
// Implementation: module-scope store + `useSyncExternalStore` so every
// consumer sees the same snapshot. The "default to active" rule fires
// once per page load — when seasons arrive and the user hasn't picked
// anything explicitly, we seed the snapshot from `is_active`.

import { useEffect, useSyncExternalStore } from "react";
import { useInhouseSeasons } from "../api/queries.js";

const STORAGE_KEY = "clownify.seasonId";
const EXPLICIT_KEY = "clownify.seasonId.explicit"; // "1" once user picks

function readStored() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw === null || raw === "" || raw === "null") return null;
    const n = Number(raw);
    return Number.isFinite(n) ? n : null;
  } catch {
    return null;
  }
}

function hasExplicitChoice() {
  try {
    return localStorage.getItem(EXPLICIT_KEY) === "1";
  } catch {
    return false;
  }
}

let snapshot = readStored();
const subscribers = new Set();

function subscribe(cb) {
  subscribers.add(cb);
  return () => subscribers.delete(cb);
}

function getSnapshot() {
  return snapshot;
}

function notify() {
  subscribers.forEach((cb) => cb());
}

function setStored(next, { explicit = true } = {}) {
  const v = next == null ? null : Number(next);
  const norm = Number.isFinite(v) ? v : null;
  if (norm === snapshot && (!explicit || hasExplicitChoice())) return;
  snapshot = norm;
  try {
    if (norm == null) localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, String(norm));
    if (explicit) localStorage.setItem(EXPLICIT_KEY, "1");
  } catch {
    /* ignore */
  }
  notify();
}

export function useSeasonFilter() {
  const seasonId = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  const seasons = useInhouseSeasons();
  const items = seasons.data?.items ?? [];
  const activeId = items.find((s) => s.is_active)?.id ?? null;

  // Default to the active season's id once the list arrives, but only if
  // the user hasn't made an explicit choice in this localStorage profile.
  useEffect(() => {
    if (!hasExplicitChoice() && snapshot == null && activeId != null) {
      setStored(activeId, { explicit: false });
    }
  }, [activeId]);

  const setSeasonId = (v) => setStored(v, { explicit: true });

  return [seasonId, setSeasonId, { seasons: items, isLoading: seasons.isLoading }];
}
