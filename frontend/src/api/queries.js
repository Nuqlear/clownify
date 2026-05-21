// React Query hooks for every backend endpoint the UI consumes.
//
// Keep these hooks 1:1 with backend routes — page components compose them but
// shouldn't construct queries inline. Query keys are arrays starting with the
// resource name, then the params that affect the response.

import { useMemo } from "react";
import {
  useQuery,
  useMutation,
  useQueryClient,
  useInfiniteQuery,
} from "@tanstack/react-query";
import { api, ApiError } from "./client.js";

// ---------- Me / auth ----------

export function useCurrentUser() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => api.get("/api/me"),
    retry: (failureCount, error) => {
      // 401/403 just means anonymous; don't retry.
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        return false;
      }
      return failureCount < 2;
    },
    staleTime: 60_000,
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/api/auth/logout"),
    onSuccess: () => {
      // Clear cached user immediately so the topbar re-renders to anonymous on
      // the next tick. Invalidate alone leaves the old value in `me.data`
      // because the post-invalidate refetch hits 401 and React Query keeps the
      // previous successful response by default.
      qc.setQueryData(["me"], null);
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export function useSubmitOnboarding() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload) => api.post("/api/onboarding", payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["me"] }),
  });
}

export function useUpdateMyCredentials() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload) => api.patch("/api/me/credentials", payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["me"] }),
  });
}

// ---------- Feed ----------

export function useFeed({ friends, limit, since, until }) {
  return useInfiniteQuery({
    queryKey: ["feed", { friends, limit, since, until }],
    queryFn: ({ pageParam }) =>
      api.get("/api/feed", { friends, limit, since, until, before: pageParam }),
    initialPageParam: undefined,
    getNextPageParam: (lastPage) => lastPage?.next_before ?? undefined,
    // Match analysis can complete in the background (parser-worker re-parses,
    // admin retriggers, ingest catches a new match). Keep the cache short so
    // navigating back into the feed surfaces the latest numbers within a few
    // seconds, and refetch on focus for the same reason.
    staleTime: 5_000,
    refetchOnWindowFocus: true,
  });
}

// ---------- Match detail ----------

export function useMatch(matchId) {
  return useQuery({
    queryKey: ["match", matchId],
    queryFn: () => api.get(`/api/match/${matchId}`),
    enabled: !!matchId,
    // Re-parses change every field in this payload (scores, stats, kills,
    // grenades, highlights). Short staleTime + refetch on focus so reopening
    // the page after a re-parse shows the new numbers.
    staleTime: 5_000,
    refetchOnWindowFocus: true,
  });
}

export function useTickSnapshot(matchId, tick) {
  return useQuery({
    queryKey: ["match-tick", matchId, tick],
    queryFn: () => api.get(`/api/match/${matchId}/tick/${tick}`),
    enabled: !!matchId && tick !== undefined && tick !== null,
    staleTime: Infinity,  // immutable per (match,tick)
  });
}

// Range of tick snapshots — one fetch covers a whole highlight window for
// the 2D replay. Backend caps the span at 2000 ticks (~30s at 64 tickrate).
export function useTickRange(matchId, start, end, enabled = true) {
  return useQuery({
    queryKey: ["match-ticks", matchId, start, end],
    queryFn: () => api.get(`/api/match/${matchId}/ticks`, { start, end }),
    enabled: !!matchId && enabled && start != null && end != null && end >= start,
    staleTime: Infinity,
  });
}

// ---------- Players ----------

export function usePlayers() {
  return useQuery({
    queryKey: ["players"],
    queryFn: () => api.get("/api/players"),
    staleTime: 60_000,
  });
}

export function usePlayerProfile(steamId, { since, until } = {}) {
  return useQuery({
    queryKey: ["player", steamId, { since, until }],
    queryFn: () => api.get(`/api/players/${steamId}`, { since, until }),
    enabled: !!steamId,
    staleTime: 5_000,
    refetchOnWindowFocus: true,
    // Keep the prior payload visible during refetch so changing the date
    // range doesn't unmount the whole profile while the new fetch is in
    // flight.
    placeholderData: (prev) => prev,
  });
}

// ---------- Leaderboard ----------

export function useLeaderboard({ metric, since, until, map, min_matches, friends }) {
  return useQuery({
    queryKey: ["leaderboard", { metric, since, until, map, min_matches, friends }],
    queryFn: () =>
      api.get("/api/leaderboard", {
        metric,
        since,
        until,
        map,
        min_matches,
        friends: friends && friends.length ? friends.join(",") : undefined,
      }),
    staleTime: 30_000,
    placeholderData: (prev) => prev,
  });
}

// ---------- Admin ----------

export function useAdminPlayers(params = {}) {
  const q = new URLSearchParams(
    Object.entries(params).filter(([_, v]) => v != null && v !== "")
  ).toString();
  return useQuery({
    queryKey: ["admin-players", params],
    queryFn: () => api.get(`/api/admin/players${q ? "?" + q : ""}`),
    staleTime: 5_000,
    placeholderData: (prev) => prev,
  });
}

export function useAdminStatus() {
  return useQuery({
    queryKey: ["admin-status"],
    queryFn: () => api.get("/api/admin/status"),
    refetchInterval: 30_000,
  });
}

export function useAdminConfig() {
  return useQuery({
    queryKey: ["admin-config"],
    queryFn: () => api.get("/api/admin/config"),
  });
}

export function useAddPlayer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload) => api.post("/api/admin/players", payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-players"] }),
  });
}

export function usePatchPlayer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ steamId, payload }) =>
      api.patch(`/api/admin/players/${steamId}`, payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-players"] });
      qc.invalidateQueries({ queryKey: ["players"] });
    },
  });
}

export function usePatchConfig() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload) => api.patch("/api/admin/config", payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-config"] }),
  });
}

export function useAdminMatches(params = {}) {
  const q = new URLSearchParams(
    Object.entries(params).filter(([_, v]) => v != null && v !== "")
  ).toString();
  return useQuery({
    queryKey: ["admin-matches", params],
    queryFn: () => api.get(`/api/admin/matches${q ? "?" + q : ""}`),
    refetchInterval: 5_000,
  });
}

export function useParseMatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (matchId) => api.post(`/api/admin/matches/${matchId}/parse`),
    onSuccess: (_, matchId) => {
      qc.invalidateQueries({ queryKey: ["admin-matches"] });
      qc.invalidateQueries({ queryKey: ["match", matchId] });
    },
  });
}

export function useDeleteMatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (matchId) => api.del(`/api/admin/matches/${matchId}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-matches"] }),
  });
}

export function useTriggerIngestNow() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/api/admin/ingest/run"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-status"] });
      qc.invalidateQueries({ queryKey: ["admin-matches"] });
    },
  });
}

// Reparse every downloaded match (demos already on S3). Fast — no
// re-downloads, just re-runs awpy + persistence.
export function useReparseCompleted() {
  return useMutation({
    mutationFn: () => api.post("/api/admin/reparse-completed"),
  });
}

// Reparse every terminal-state match: re-runs the parse for demos on S3,
// re-downloads then re-parses for skipped/cancelled/failed rows.
export function useReparseAll() {
  return useMutation({
    mutationFn: () => api.post("/api/admin/reparse-all"),
  });
}

// ---------- Highlight types registry ----------
// The registry is static across requests (changes only on backend deploy),
// so cache it indefinitely. `staleTime: Infinity` means no refetch on
// remount / focus; `gcTime: Infinity` means it stays in cache until the
// tab closes.

export function useHighlightTypes() {
  return useQuery({
    queryKey: ["highlight-types"],
    queryFn: () => api.get("/api/highlight-types"),
    staleTime: 5 * 60_000,
    gcTime: Infinity,
  });
}

// Returns a Map<key, {key, label, description, polarity, base_score}> built
// from the registry response. Empty Map until the response lands — callers
// should fall back to `prettyHighlightType(key)` for unknown / legacy
// types. Memoized so .get() lookups inside .map() are O(1).

export function useHighlightTypeLookup() {
  const { data } = useHighlightTypes();
  return useMemo(() => {
    const map = new Map();
    (data?.types ?? []).forEach((t) => map.set(t.key, t));
    return map;
  }, [data]);
}

// ---------- Badge types registry ----------
// Static across requests; we cache for 5 minutes so backend deploys
// (which add new badges) eventually flow to the UI without a hard
// browser refresh. Stays in cache for the lifetime of the tab via
// gcTime: Infinity so repeated mounts don't re-fetch.

export function useBadgeTypes() {
  return useQuery({
    queryKey: ["badge-types"],
    queryFn: () => api.get("/api/badge-types"),
    staleTime: 5 * 60_000,
    gcTime: Infinity,
  });
}

export function useBadgeTypeLookup() {
  const { data } = useBadgeTypes();
  return useMemo(() => {
    const map = new Map();
    (data?.types ?? []).forEach((t) => map.set(t.key, t));
    return map;
  }, [data]);
}
