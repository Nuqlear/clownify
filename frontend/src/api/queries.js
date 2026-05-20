// React Query hooks for every backend endpoint the UI consumes.
//
// Keep these hooks 1:1 with backend routes — page components compose them but
// shouldn't construct queries inline. Query keys are arrays starting with the
// resource name, then the params that affect the response.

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

export function useFeed({ friends, limit }) {
  return useInfiniteQuery({
    queryKey: ["feed", { friends, limit }],
    queryFn: ({ pageParam }) =>
      api.get("/api/feed", { friends, limit, before: pageParam }),
    initialPageParam: undefined,
    getNextPageParam: (lastPage) => lastPage?.next_before ?? undefined,
    staleTime: 30_000,
  });
}

// ---------- Match detail ----------

export function useMatch(matchId) {
  return useQuery({
    queryKey: ["match", matchId],
    queryFn: () => api.get(`/api/match/${matchId}`),
    enabled: !!matchId,
    staleTime: 5 * 60_000,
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
    staleTime: 30_000,
  });
}

// ---------- Leaderboard ----------

export function useLeaderboard({ metric, since, until, map, min_matches }) {
  return useQuery({
    queryKey: ["leaderboard", { metric, since, until, map, min_matches }],
    queryFn: () =>
      api.get("/api/leaderboard", { metric, since, until, map, min_matches }),
    staleTime: 30_000,
  });
}

// ---------- Admin ----------

export function useAdminPlayers() {
  return useQuery({
    queryKey: ["admin-players"],
    queryFn: () => api.get("/api/admin/players"),
    staleTime: 30_000,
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

export function useBackfillJobs() {
  return useQuery({
    queryKey: ["admin-backfill"],
    queryFn: () => api.get("/api/admin/backfill"),
    refetchInterval: 5_000,
  });
}

export function useStartBackfill() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload) => api.post("/api/admin/backfill", payload),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-backfill"] }),
  });
}

export function useReparseMatch() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (matchId) => api.post(`/api/admin/matches/${matchId}/reparse`),
    onSuccess: (_, matchId) => {
      qc.invalidateQueries({ queryKey: ["match", matchId] });
    },
  });
}

export function useReparseAll() {
  return useMutation({
    mutationFn: () => api.post("/api/admin/reparse-all"),
  });
}

export function useCancelReparses() {
  return useMutation({
    mutationFn: () => api.post("/api/admin/reparse/cancel"),
  });
}
