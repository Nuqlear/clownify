// Feed — polymorphic typed-item stream interleaved by occurred_at,
// filterable by friend AND-selection, date range, match-type (premier /
// inhouse / all), and season (inhouse rows only) via the global topbar
// controls. URL state for friend / date filters lives in
// ?friends= / ?since= / ?until=; match-type and season are sticky
// preferences persisted in localStorage by the topbar.

import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router-dom";

import { useFeed } from "../api/queries.js";
import { useMatchTypeFilter } from "../hooks/useMatchTypeFilter.js";
import { useSeasonFilter } from "../hooks/useSeasonFilter.js";
import { DateRangePicker } from "../components/DateRangePicker.jsx";
import { FriendFilter } from "../components/FriendFilter.jsx";
import { resolveFeedCard } from "../components/feed/FeedItemRegistry.js";
import { Empty, ErrorBox, Loading } from "../components/Loading.jsx";

export function Feed() {
  const [search, setSearch] = useSearchParams();
  const friends = parseFriendsParam(search.get("friends"));
  const since = search.get("since") || null;
  const until = search.get("until") || null;
  const setFriends = (next) => {
    const sp = new URLSearchParams(search);
    if (next.length === 0) sp.delete("friends");
    else sp.set("friends", next.join(","));
    setSearch(sp, { replace: true });
  };
  const setRange = ({ since: nextSince, until: nextUntil }) => {
    const sp = new URLSearchParams(search);
    if (nextSince) sp.set("since", nextSince);
    else sp.delete("since");
    if (nextUntil) sp.set("until", nextUntil);
    else sp.delete("until");
    setSearch(sp, { replace: true });
  };

  const [source] = useMatchTypeFilter();
  const [seasonId] = useSeasonFilter();
  // Season filter is meaningful only when inhouse rows can appear in the
  // feed. For source='premier', skip the param entirely so the backend
  // doesn't bother joining inhouse_lobbies.
  const seasonArg = source === "premier" ? undefined : seasonId ?? undefined;
  const feed = useFeed({ friends, limit: 25, since, until, source, season_id: seasonArg });

  // Infinite-scroll sentinel.
  const sentinel = useRef(null);
  useEffect(() => {
    if (!sentinel.current || !feed.hasNextPage) return;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && !feed.isFetchingNextPage) {
          feed.fetchNextPage();
        }
      },
      { rootMargin: "200px" },
    );
    obs.observe(sentinel.current);
    return () => obs.disconnect();
  }, [feed.hasNextPage, feed.isFetchingNextPage, feed.fetchNextPage]);

  const items = feed.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      <div
        style={{
          display: "flex",
          alignItems: "flex-end",
          justifyContent: "space-between",
          gap: 20,
          flexWrap: "wrap",
        }}
      >
        <div>
          <h1
            style={{
              fontSize: 44,
              fontWeight: 600,
              color: "var(--fg-0)",
              letterSpacing: "-0.02em",
              lineHeight: 1.05,
              margin: 0,
            }}
          >
            what we&rsquo;ve been up to.
          </h1>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 10, alignItems: "flex-end" }}>
          <FriendFilter selected={friends} onChange={setFriends} />
          <DateRangePicker value={{ since, until }} onChange={setRange} presets={["all", "custom"]} />
        </div>
      </div>

      {feed.isLoading && <Loading label="counting frags…" />}
      {feed.isError && <ErrorBox error={feed.error} />}

      {feed.isSuccess && items.length === 0 && (
        <div
          style={{
            padding: 60,
            textAlign: "center",
            color: "var(--fg-3)",
            fontSize: 13,
            border: "1px dashed var(--border)",
            borderRadius: "var(--radius-lg)",
          }}
        >
          {source === "inhouse"
            ? (
              <>
                no inhouse matches yet — admins can create one from{" "}
                <a href="/admin/inhouse/lobbies/new" style={{ color: "var(--accent)" }}>
                  /admin/inhouse/lobbies/new
                </a>
                .
              </>
            )
            : friends.length === 0
              ? "no matches yet. play one."
              : "no matches include all of those friends. try fewer."}
        </div>
      )}

      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {items.map((item) => {
          const Card = resolveFeedCard(item.type);
          return <Card key={item.id} item={item} />;
        })}
      </div>

      <div ref={sentinel} style={{ height: 1 }} />
      {feed.isFetchingNextPage && (
        <div
          style={{
            textAlign: "center",
            padding: "20px 0",
            color: "var(--fg-3)",
            fontFamily: "var(--font-mono)",
            fontSize: 12,
          }}
        >
          ↓ loading more
        </div>
      )}
      {!feed.hasNextPage && items.length > 0 && (
        <div
          style={{
            textAlign: "center",
            padding: "20px 0",
            color: "var(--fg-3)",
            fontFamily: "var(--font-mono)",
            fontSize: 12,
          }}
        >
          end of feed.
        </div>
      )}
    </div>
  );
}

function parseFriendsParam(raw) {
  if (!raw) return [];
  return raw.split(",").map((s) => s.trim()).filter(Boolean);
}
