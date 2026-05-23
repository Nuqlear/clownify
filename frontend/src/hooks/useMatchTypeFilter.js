// Global "match type" filter — drives the topbar pill row and propagates
// to every list query (feed, leaderboard, profile, matches, highlights).
//
// Persistence: localStorage only. We intentionally don't sync to the URL
// — the user wanted the filter to be a sticky personal preference, not
// part of shareable links. Pasting a link to a friend should land them
// on the same page, with their own filter scope.
//
// Implementation: a module-scope external store + `useSyncExternalStore`.
// Every consumer of `useMatchTypeFilter()` reads from the same snapshot,
// so a click on the topbar pill rerenders the Feed page's hook instance
// in the same tick — no event dispatch, no closure timing pitfalls.

import { useSyncExternalStore } from "react";

const STORAGE_KEY = "clownify.matchType";
const VALID = ["all", "premier", "inhouse"];

function normalize(v) {
  return VALID.includes(v) ? v : null;
}

function readStored() {
  try {
    return normalize(localStorage.getItem(STORAGE_KEY)) ?? "all";
  } catch {
    return "all";
  }
}

// Module-scope store.
let snapshot = readStored();
const subscribers = new Set();

function subscribe(cb) {
  subscribers.add(cb);
  return () => subscribers.delete(cb);
}

function getSnapshot() {
  return snapshot;
}

function setStored(next) {
  const v = normalize(next) ?? "all";
  if (v === snapshot) return;
  snapshot = v;
  try {
    localStorage.setItem(STORAGE_KEY, v);
  } catch {
    /* ignore (SSR / disabled storage) */
  }
  subscribers.forEach((cb) => cb());
}

export function useMatchTypeFilter() {
  const source = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  return [source, setStored];
}

export const MATCH_TYPE_VALUES = VALID;
