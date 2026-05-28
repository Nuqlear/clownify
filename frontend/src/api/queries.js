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
//
// The feed is a polymorphic typed-item stream (design D12):
//
//   { items: [{id, type, occurred_at, payload}], next_cursor }
//
// `source` ("all" | "premier" | "inhouse") comes from the topbar
// match-type filter via `useMatchTypeFilter` — pass it through.

export function useFeed({ friends, limit, since, until, source, season_id }) {
  return useInfiniteQuery({
    queryKey: ["feed", { friends, limit, since, until, source, season_id }],
    queryFn: ({ pageParam }) =>
      api.get("/api/feed", {
        friends,
        limit,
        since,
        until,
        source,
        season_id,
        cursor: pageParam,
      }),
    initialPageParam: undefined,
    getNextPageParam: (lastPage) => lastPage?.next_cursor ?? undefined,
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

// Clown / mvp voting for an inhouse match. The tally repaints live as
// friends vote, so keep a short staleTime + a relaxed poll.
export function useMatchVotes(matchId, enabled = true) {
  return useQuery({
    queryKey: ["match-votes", matchId],
    queryFn: () => api.get(`/api/match/${matchId}/votes`),
    enabled: !!matchId && enabled,
    staleTime: 5_000,
    refetchInterval: 15_000,
    refetchOnWindowFocus: true,
  });
}

export function useCastMatchVote(matchId) {
  const qc = useQueryClient();
  return useMutation({
    // payload: { category: "clown"|"mvp", target_steam_id: string|null }
    mutationFn: (payload) => api.post(`/api/match/${matchId}/vote`, payload),
    // The endpoint returns the full voting state; prime the cache so the
    // Votes tab repaints instantly, and invalidate the match so the
    // scoreboard badges (derived from match.awards) refresh too.
    onSuccess: (data) => {
      qc.setQueryData(["match-votes", matchId], data);
      qc.invalidateQueries({ queryKey: ["match", matchId] });
    },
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

// The 2D-replay tick window is streamed, not fetched — see
// `api/useTickStream.js` (NDJSON via fetch, plays as it arrives).

// ---------- Players ----------

export function usePlayers() {
  return useQuery({
    queryKey: ["players"],
    queryFn: () => api.get("/api/players"),
    staleTime: 60_000,
  });
}

export function usePlayerProfile(steamId, { since, until, match_type, season_id } = {}) {
  return useQuery({
    queryKey: ["player", steamId, { since, until, match_type, season_id }],
    queryFn: () =>
      api.get(`/api/players/${steamId}`, { since, until, match_type, season_id }),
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

export function useLeaderboard({ metric, since, until, map, min_matches, friends, match_type, season_id }) {
  return useQuery({
    queryKey: ["leaderboard", { metric, since, until, map, min_matches, friends, match_type, season_id }],
    queryFn: () =>
      api.get("/api/leaderboard", {
        metric,
        since,
        until,
        map,
        min_matches,
        friends: friends && friends.length ? friends.join(",") : undefined,
        match_type,
        season_id,
      }),
    staleTime: 30_000,
    placeholderData: (prev) => prev,
  });
}

// ---------- Records ----------
//
// One payload carries every record section (hall of fame, side splits,
// lowlights, streaks, lifetime totals, inhouse rating). Same filter axes as
// the leaderboard — match_type + season_id come from the topbar hooks, the
// rest from in-page URL state.

export function useRecords({ since, until, map, friends, match_type, season_id } = {}) {
  return useQuery({
    queryKey: ["records", { since, until, map, friends, match_type, season_id }],
    queryFn: () =>
      api.get("/api/records", {
        since,
        until,
        map,
        friends: friends && friends.length ? friends.join(",") : undefined,
        match_type,
        season_id,
      }),
    staleTime: 30_000,
    placeholderData: (prev) => prev,
  });
}

export function useSynergy({ since, until, map, friends, match_type, season_id } = {}) {
  return useQuery({
    queryKey: ["synergy", { since, until, map, friends, match_type, season_id }],
    queryFn: () =>
      api.get("/api/synergy", {
        since,
        until,
        map,
        friends: friends && friends.length ? friends.join(",") : undefined,
        match_type,
        season_id,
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
      // An admin can grant/revoke their own admin role here; refetch /me so
      // the topbar link + route guard re-evaluate immediately.
      qc.invalidateQueries({ queryKey: ["me"] });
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
    onSuccess: (_, matchId) => {
      qc.invalidateQueries({ queryKey: ["admin-matches"] });
      qc.removeQueries({ queryKey: ["match", matchId] });
      qc.invalidateQueries({ queryKey: ["feed"] });
      qc.invalidateQueries({ queryKey: ["inhouse-lobbies"] });
      qc.invalidateQueries({ queryKey: ["inhouse-lobby"] });
      qc.invalidateQueries({ queryKey: ["matches"] });
    },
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

// Bulk-promote every `download='skipped'` row to `queued` — the
// onboarding-backfill case. Mirrors the per-row parse endpoint.
export function useReparseSkipped() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/api/admin/reparse-skipped"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-matches"] }),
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

// ---------- Inhouse league ----------
// All inhouse endpoints share a 5s staleTime — lobby state mutates
// quickly during a live match, but doesn't change often once a series
// completes.

export function useInhouseStatus() {
  return useQuery({
    queryKey: ["inhouse-status"],
    queryFn: () => api.get("/api/inhouse/status"),
    staleTime: 5_000,
    refetchInterval: 10_000,
  });
}

export function useInhouseSeasons() {
  return useQuery({
    queryKey: ["inhouse-seasons"],
    queryFn: () => api.get("/api/inhouse/seasons"),
    staleTime: 60_000,
  });
}

export function useInhouseMaps() {
  return useQuery({
    queryKey: ["inhouse-maps"],
    queryFn: () => api.get("/api/inhouse/maps"),
    staleTime: 60 * 60_000,
  });
}

export function useInhouseLobbies({ season_id, limit } = {}) {
  return useQuery({
    queryKey: ["inhouse-lobbies", { season_id, limit }],
    queryFn: () => api.get("/api/inhouse/lobbies", { season_id, limit }),
    staleTime: 5_000,
    refetchInterval: 10_000,
  });
}

export function useInhouseLobby(lobbyId) {
  return useQuery({
    queryKey: ["inhouse-lobby", lobbyId],
    queryFn: () => api.get(`/api/inhouse/lobbies/${lobbyId}`),
    enabled: !!lobbyId,
    staleTime: 3_000,
    // While the launch is in flight the UI is a live status board
    // (worker progresses through scale-up → matchzy boot → loadmatch).
    // Once launch is terminal we drop back to a relaxed poll just to
    // pick up matchzy series-state webhook flips.
    refetchInterval: (query) => {
      const d = query?.state?.data;
      // A live veto/vote is a real-time board — poll fast so vote tallies
      // and ban progress repaint promptly across everyone watching.
      if (d?.selection?.status === "in_progress") return 2_500;
      const ls = d?.launch_status;
      if (ls === "queued" || ls === "in_progress") return 2_500;
      return 5_000;
    },
  });
}

export function usePlayerRatingHistory(steamId, { season_id, since, until } = {}) {
  return useQuery({
    queryKey: ["rating-history", steamId, { season_id, since, until }],
    queryFn: () =>
      api.get(`/api/players/${steamId}/rating-history`, { season_id, since, until }),
    enabled: !!steamId,
    staleTime: 30_000,
  });
}

export function useStartInhouseSeason() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload) => api.post("/api/admin/inhouse/seasons", payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["inhouse-seasons"] });
      qc.invalidateQueries({ queryKey: ["inhouse-status"] });
    },
  });
}

export function useCloseActiveInhouseSeason() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post("/api/admin/inhouse/seasons/active/close"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["inhouse-seasons"] });
      qc.invalidateQueries({ queryKey: ["inhouse-status"] });
    },
  });
}

export function useLastLobbyRoster() {
  return useQuery({
    queryKey: ["inhouse-last-roster"],
    queryFn: () => api.get("/api/admin/inhouse/lobbies/last-roster"),
    staleTime: 30_000,
  });
}

export function useCreateInhouseLobby() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload) => api.post("/api/admin/inhouse/lobbies", payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["inhouse-status"] });
      qc.invalidateQueries({ queryKey: ["inhouse-lobbies"] });
    },
  });
}

export function useCastMapVote(lobbyId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (map) => api.post(`/api/inhouse/lobbies/${lobbyId}/vote`, { map }),
    // The endpoint returns the full lobby detail; prime the cache so the
    // panel repaints without waiting for the next poll.
    onSuccess: (data) => {
      qc.setQueryData(["inhouse-lobby", lobbyId], data);
      qc.invalidateQueries({ queryKey: ["inhouse-lobby", lobbyId] });
    },
  });
}

export function useForceResolveSelection(lobbyId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post(`/api/admin/inhouse/lobbies/${lobbyId}/selection/resolve`),
    onSuccess: (data) => {
      qc.setQueryData(["inhouse-lobby", lobbyId], data);
      qc.invalidateQueries({ queryKey: ["inhouse-lobby", lobbyId] });
      qc.invalidateQueries({ queryKey: ["inhouse-status"] });
    },
  });
}

export function useForceMap(lobbyId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (map) =>
      api.post(`/api/admin/inhouse/lobbies/${lobbyId}/selection/force-map`, { map }),
    onSuccess: (data) => {
      qc.setQueryData(["inhouse-lobby", lobbyId], data);
      qc.invalidateQueries({ queryKey: ["inhouse-lobby", lobbyId] });
      qc.invalidateQueries({ queryKey: ["inhouse-status"] });
    },
  });
}

export function useCancelInhouseLobby() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (lobbyId) => api.post(`/api/admin/inhouse/lobbies/${lobbyId}/cancel`),
    onSuccess: (_, lobbyId) => {
      qc.invalidateQueries({ queryKey: ["inhouse-status"] });
      qc.invalidateQueries({ queryKey: ["inhouse-lobbies"] });
      qc.invalidateQueries({ queryKey: ["inhouse-lobby", lobbyId] });
    },
  });
}

export function useDeleteInhouseLobby() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (lobbyId) => api.del(`/api/admin/inhouse/lobbies/${lobbyId}`),
    onSuccess: (_, lobbyId) => {
      qc.invalidateQueries({ queryKey: ["inhouse-status"] });
      qc.invalidateQueries({ queryKey: ["inhouse-lobbies"] });
      qc.removeQueries({ queryKey: ["inhouse-lobby", lobbyId] });
      qc.invalidateQueries({ queryKey: ["feed"] });
    },
  });
}

// ---------- Skin economy ----------

export function useBalance(steamId) {
  return useQuery({
    queryKey: ["balance", steamId],
    queryFn: () => api.get(`/api/players/${steamId}/balance`),
    enabled: !!steamId,
  });
}

// Paginated wallet history (infinite scroll). `topupsOnly` keeps just
// site-action top-ups (positive, skin sales excluded). Each page also carries
// the full `balance`, but the wallet total is read from `useBalance`.
export function useBalanceHistory(steamId, { topupsOnly = false, limit = 50 } = {}) {
  return useInfiniteQuery({
    queryKey: ["balance-history", steamId, { topupsOnly, limit }],
    queryFn: ({ pageParam }) =>
      api.get(`/api/players/${steamId}/balance`, {
        limit,
        before: pageParam,
        topups_only: topupsOnly || undefined,
      }),
    initialPageParam: undefined,
    getNextPageParam: (lastPage) => lastPage?.next_cursor ?? undefined,
    enabled: !!steamId,
  });
}

export function useInventory(steamId) {
  return useQuery({
    queryKey: ["inventory", steamId],
    queryFn: () => api.get(`/api/players/${steamId}/inventory`),
    enabled: !!steamId,
  });
}

export function useSkinCatalog(filters, { enabled = true } = {}) {
  return useQuery({
    queryKey: ["skin-catalog", filters],
    queryFn: () => api.get("/api/skins/catalog", filters),
    enabled,
  });
}

export function useCases() {
  return useQuery({ queryKey: ["skin-cases"], queryFn: () => api.get("/api/skins/cases") });
}

// Configured earn amounts (cents) so the "earn" tab explains how balance
// grows without hardcoding numbers that drift from backend settings.
export function useEconomyRules() {
  return useQuery({
    queryKey: ["economy-rules"],
    queryFn: () => api.get("/api/skins/economy-rules"),
    staleTime: Infinity,
  });
}

export function useUpgradeOdds(steamId, stakePlayerSkinId, targetCatalogId, targetWear) {
  return useQuery({
    queryKey: ["upgrade-odds", stakePlayerSkinId, targetCatalogId, targetWear ?? null],
    queryFn: () =>
      api.get("/api/skins/upgrade/odds", {
        stake_player_skin_id: stakePlayerSkinId,
        target_catalog_id: targetCatalogId,
        target_wear: targetWear ?? undefined,
      }),
    enabled: !!stakePlayerSkinId && !!targetCatalogId,
    retry: false,
  });
}

// Invalidate the wallet + inventory for `steamId` after a spend/grant.
function invalidateWallet(qc, steamId) {
  qc.invalidateQueries({ queryKey: ["balance", steamId] });
  qc.invalidateQueries({ queryKey: ["balance-history", steamId] });
  qc.invalidateQueries({ queryKey: ["inventory", steamId] });
}

export function useEquipSkin(steamId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (playerSkinId) => api.post("/api/skins/equip", { player_skin_id: playerSkinId }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["inventory", steamId] }),
  });
}

export function useUnequipSkin(steamId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (weaponDefindex) =>
      api.post("/api/skins/unequip", { weapon_defindex: weaponDefindex }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["inventory", steamId] }),
  });
}

export function useOpenCase(steamId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (caseKey) => api.post(`/api/skins/cases/${caseKey}/open`),
    onSuccess: () => invalidateWallet(qc, steamId),
  });
}

export function useUpgradeSkin(steamId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ stakePlayerSkinId, targetCatalogId, targetWear }) =>
      api.post("/api/skins/upgrade", {
        stake_player_skin_id: stakePlayerSkinId,
        target_catalog_id: targetCatalogId,
        target_wear: targetWear ?? undefined,
      }),
    onSuccess: () => invalidateWallet(qc, steamId),
  });
}

export function useSwapSkin(steamId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ stakePlayerSkinId, targetCatalogId, targetWear }) =>
      api.post("/api/skins/swap", {
        stake_player_skin_id: stakePlayerSkinId,
        target_catalog_id: targetCatalogId,
        target_wear: targetWear ?? undefined,
      }),
    onSuccess: () => invalidateWallet(qc, steamId),
  });
}

export function useSellSkin(steamId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (playerSkinId) => api.post("/api/skins/sell", { player_skin_id: playerSkinId }),
    onSuccess: () => invalidateWallet(qc, steamId),
  });
}

export function useSellAllSkins(steamId) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (playerSkinIds) =>
      api.post("/api/skins/sell-all", { player_skin_ids: playerSkinIds }),
    onSuccess: () => invalidateWallet(qc, steamId),
  });
}

export function useSetBalance() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ steamId, balance }) =>
      api.post(`/api/admin/players/${steamId}/balance`, { balance }),
    onSuccess: (_data, { steamId }) => {
      qc.invalidateQueries({ queryKey: ["balance", steamId] });
      qc.invalidateQueries({ queryKey: ["balance", Number(steamId)] });
    },
  });
}
