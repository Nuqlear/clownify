"""Read-API integration tests against the real Postgres.

Seeds a small fixture corpus (3 friends, 1 non-friend, 2 parsed matches)
through the real ORM, then exercises every public read endpoint via the
FastAPI ASGI app over an in-process httpx transport. No mocking of the
DB or the routers — this is the canary that the SQL queries actually
match the schema.

What this proves end-to-end:
  * /api/feed returns cards with friend rows + highlight teasers.
  * /api/feed?friends=X,Y filters with AND semantics.
  * /api/match/:id returns full per-match payload with deep-link URIs.
  * /api/match/:id/tick/:tick snaps to nearest stored tick.
  * /api/players lists is_friend=True players only.
  * /api/players/:id returns 404 for non-friends, full profile for friends.
  * /api/players/:id?window=7d shrinks aggregates appropriately.
  * /api/leaderboard ranks friends by the requested metric.

Tests share the `clean_db` truncate fixture from conftest.py.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.db import async_session_maker
from app.main import app
from app.models.event import Grenade, Kill
from app.models.highlight import HighlightCandidate
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.round import Round
from app.models.stats import MatchPlayerStats
from app.models.tick import TickSnapshot
from tests.integration.conftest import TEST_MATCH_ID_BASE


# Three friends + one non-friend opponent — enough to exercise feed filtering,
# synergy joins, and the non-friend-404 path on player profile.
FRIEND_A = 76561190000000001
FRIEND_B = 76561190000000002
FRIEND_C = 76561190000000003
OPPONENT = 76561190000000099


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """ASGI httpx client bound to the live FastAPI app."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def seeded(clean_db) -> AsyncIterator[None]:
    """Plant two matches, three friends, and a couple of highlights.

    Match 1: 2 days ago — A + B friends, played together, A won. Has highlights.
    Match 2: 20 days ago — A + C friends, A lost. No highlights yet (parse pending).
    """
    now = datetime.now(timezone.utc)
    match1_id = TEST_MATCH_ID_BASE + 101
    match2_id = TEST_MATCH_ID_BASE + 102

    async with async_session_maker() as db:
        # Players
        db.add_all(
            [
                Player(steam_id=FRIEND_A, display_name="Adam", alias="adam", is_friend=True),
                Player(steam_id=FRIEND_B, display_name="Bobo", is_friend=True),
                Player(steam_id=FRIEND_C, display_name="Carl", is_friend=True),
                Player(steam_id=OPPONENT, display_name="Stranger", is_friend=False),
            ]
        )
        await db.commit()

        # Match 1 — fully parsed, A + B won on T side, opponent on CT.
        # Commit the parent Match row before adding dependents so the FK
        # closure is fully resolved before the bulk flush.
        db.add(
            Match(
                steam_match_id=match1_id,
                map="de_mirage",
                played_at=now - timedelta(days=2),
                duration_seconds=2400,
                final_score_t=13,
                final_score_ct=9,
                download_status="complete",
                analysis_status="complete",
            )
        )
        await db.commit()

        db.add_all(
            [
                MatchPlayer(match_id=match1_id, steam_id=FRIEND_A, side_start="T", team_score=13),
                MatchPlayer(match_id=match1_id, steam_id=FRIEND_B, side_start="T", team_score=13),
                MatchPlayer(match_id=match1_id, steam_id=OPPONENT, side_start="CT", team_score=9),
            ]
        )
        db.add_all(
            [
                MatchPlayerStats(
                    match_id=match1_id,
                    steam_id=FRIEND_A,
                    kills=25,
                    deaths=15,
                    assists=4,
                    kd_ratio=1.67,
                    adr=95.2,
                    headshot_percent=52.0,
                    kast_percent=82.0,
                    rating_hltv=1.34,
                    multi_3k=2,
                    multi_4k=1,
                    multi_5k=0,
                    clutch_1v1_won=1,
                    clutch_1v2_won=1,
                    opening_kills=4,
                    opening_deaths=2,
                    opening_duel_attempts=6,
                    opening_duel_wins=4,
                    util_damage_total=120,
                ),
                MatchPlayerStats(
                    match_id=match1_id,
                    steam_id=FRIEND_B,
                    kills=18,
                    deaths=18,
                    assists=6,
                    kd_ratio=1.0,
                    adr=72.5,
                    headshot_percent=38.0,
                    kast_percent=68.0,
                    rating_hltv=0.95,
                    opening_duel_attempts=3,
                    opening_duel_wins=1,
                ),
                MatchPlayerStats(
                    match_id=match1_id,
                    steam_id=OPPONENT,
                    kills=22,
                    deaths=20,
                    assists=3,
                    kd_ratio=1.1,
                    adr=80.0,
                    headshot_percent=40.0,
                    kast_percent=70.0,
                    rating_hltv=1.05,
                ),
            ]
        )
        db.add_all(
            [
                Round(
                    match_id=match1_id,
                    round_number=1,
                    outcome="T_win",
                    winner_side="T",
                    duration_seconds=85.0,
                ),
                Round(
                    match_id=match1_id,
                    round_number=2,
                    outcome="CT_win",
                    winner_side="CT",
                    duration_seconds=92.0,
                ),
            ]
        )
        # Two kills + one grenade so match detail has a body.
        db.add_all(
            [
                Kill(
                    match_id=match1_id,
                    round_number=1,
                    tick=128,
                    killer_steam_id=FRIEND_A,
                    victim_steam_id=OPPONENT,
                    weapon="ak47",
                    headshot=True,
                ),
                Kill(
                    match_id=match1_id,
                    round_number=2,
                    tick=256,
                    killer_steam_id=OPPONENT,
                    victim_steam_id=FRIEND_B,
                    weapon="m4a1",
                    headshot=False,
                ),
            ]
        )
        db.add(
            Grenade(
                match_id=match1_id,
                round_number=1,
                tick_throw=100,
                thrower_steam_id=FRIEND_A,
                grenade_type="smoke",
                throw_position={"x": 100.0, "y": 200.0, "z": 50.0},
                trajectory=[{"tick": 100, "x": 100.0, "y": 200.0, "z": 50.0}],
            )
        )
        db.add_all(
            [
                HighlightCandidate(
                    match_id=match1_id,
                    round_number=1,
                    type="multi_3k",
                    player_steam_id=FRIEND_A,
                    tick_start=128,
                    tick_end=200,
                    description="3K",
                    significance_score=80,
                ),
                HighlightCandidate(
                    match_id=match1_id,
                    round_number=2,
                    type="clutch_1v2_won",
                    player_steam_id=FRIEND_A,
                    tick_start=256,
                    tick_end=400,
                    description="1v2",
                    significance_score=70,
                ),
                HighlightCandidate(
                    match_id=match1_id,
                    round_number=1,
                    type="opening_kill",
                    player_steam_id=FRIEND_B,
                    tick_start=128,
                    tick_end=130,
                    description="Opener",
                    significance_score=20,
                ),
            ]
        )

        # Tick snapshots for the timeline scrubber test.
        for tick in (120, 128, 200):
            db.add(
                TickSnapshot(
                    match_id=match1_id,
                    tick=tick,
                    steam_id=FRIEND_A,
                    x=100.0,
                    y=200.0,
                    z=50.0,
                    yaw=0.0,
                    pitch=0.0,
                )
            )

        # Match 2 — older, A + C, A lost. Marked complete so it surfaces in
        # the feed; per-player stats intentionally absent to verify the feed
        # still renders without them.
        db.add(
            Match(
                steam_match_id=match2_id,
                map="de_dust2",
                played_at=now - timedelta(days=20),
                duration_seconds=2100,
                final_score_t=8,
                final_score_ct=13,
                download_status="complete",
                analysis_status="complete",
            )
        )
        await db.commit()

        db.add_all(
            [
                MatchPlayer(match_id=match2_id, steam_id=FRIEND_A, side_start="T", team_score=8),
                MatchPlayer(match_id=match2_id, steam_id=FRIEND_C, side_start="T", team_score=8),
                MatchPlayer(match_id=match2_id, steam_id=OPPONENT, side_start="CT", team_score=13),
            ]
        )
        await db.commit()

    yield


@pytest.mark.asyncio
async def test_feed_returns_recent_matches(seeded, client) -> None:
    resp = await client.get("/api/feed")
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    # Two seeded matches, newest first.
    assert len(data["items"]) == 2
    # Items are typed envelopes — match content lives under .payload.
    assert data["items"][0]["type"] == "premier_match"
    assert data["items"][0]["payload"]["map"] == "de_mirage"
    assert data["items"][1]["payload"]["map"] == "de_dust2"


@pytest.mark.asyncio
async def test_feed_filter_and_semantics(seeded, client) -> None:
    """Selecting A AND B narrows to match 1; A AND C narrows to match 2."""
    resp = await client.get(f"/api/feed?friends={FRIEND_A},{FRIEND_B}")
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["payload"]["map"] == "de_mirage"

    resp2 = await client.get(f"/api/feed?friends={FRIEND_A},{FRIEND_C}")
    assert resp2.status_code == 200
    items2 = resp2.json()["items"]
    assert len(items2) == 1
    assert items2[0]["payload"]["map"] == "de_dust2"


@pytest.mark.asyncio
async def test_feed_friend_row_includes_stats(seeded, client) -> None:
    """Each friend row inside a card carries the per-player stats."""
    resp = await client.get(f"/api/feed?friends={FRIEND_A}")
    assert resp.status_code == 200
    items = resp.json()["items"]
    mirage = next(i["payload"] for i in items if i["payload"]["map"] == "de_mirage")
    rows = {r["steam_id"]: r for r in mirage["friends"]}
    assert str(FRIEND_A) in rows
    assert str(FRIEND_B) in rows
    # Opponent isn't a friend → no row.
    assert str(OPPONENT) not in rows
    assert rows[str(FRIEND_A)]["kills"] == 25
    assert rows[str(FRIEND_A)]["top_highlight_type"] == "multi_3k"


@pytest.mark.asyncio
async def test_feed_highlight_teasers_top_2(seeded, client) -> None:
    """The card surfaces only the top-2 highlights but reports the total count."""
    resp = await client.get("/api/feed")
    items = resp.json()["items"]
    mirage = next(i["payload"] for i in items if i["payload"]["map"] == "de_mirage")
    assert len(mirage["highlights"]) == 2
    assert mirage["highlight_count"] == 3  # 3 stored in DB
    # Highest-significance first.
    assert mirage["highlights"][0]["type"] == "multi_3k"
    # steam:// deep links are disabled post-S3 migration.
    assert mirage["highlights"][0]["steam_deep_link"] is None


@pytest.mark.asyncio
async def test_feed_pagination_cursor(seeded, client) -> None:
    """`limit=1` returns one match and a usable `next_cursor`."""
    resp = await client.get("/api/feed?limit=1")
    data = resp.json()
    assert len(data["items"]) == 1
    assert data["next_cursor"] is not None

    # The cursor should fetch the older match next.
    resp2 = await client.get(f"/api/feed?limit=1&cursor={data['next_cursor']}")
    data2 = resp2.json()
    assert len(data2["items"]) == 1
    assert data2["items"][0]["payload"]["map"] != data["items"][0]["payload"]["map"]


@pytest.mark.asyncio
async def test_match_detail_full_payload(seeded, client) -> None:
    match_id = TEST_MATCH_ID_BASE + 101
    resp = await client.get(f"/api/match/{match_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["map"] == "de_mirage"
    assert len(data["players"]) == 3  # 2 friends + 1 opponent
    assert len(data["rounds"]) == 2
    assert len(data["kills"]) == 2
    assert len(data["grenades"]) == 1
    assert len(data["highlights"]) == 3
    # steam:// deep links are disabled post-S3 migration.
    assert data["highlights"][0]["steam_deep_link"] is None


@pytest.mark.asyncio
async def test_match_detail_404(seeded, client) -> None:
    resp = await client.get("/api/match/999999999")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_match_tick_snapshot_snaps_to_nearest(seeded, client) -> None:
    """Asking for an unstored tick returns the nearest stored tick at or below."""
    match_id = TEST_MATCH_ID_BASE + 101
    resp = await client.get(f"/api/match/{match_id}/tick/150")
    assert resp.status_code == 200
    data = resp.json()
    assert data["tick"] == 128  # stored ticks are 120, 128, 200
    assert data["requested_tick"] == 150
    assert len(data["players"]) == 1


@pytest.mark.asyncio
async def test_players_list_is_friends_only(seeded, client) -> None:
    resp = await client.get("/api/players")
    assert resp.status_code == 200
    rows = resp.json()
    ids = {r["steam_id"] for r in rows}
    assert ids == {str(FRIEND_A), str(FRIEND_B), str(FRIEND_C)}
    # OPPONENT must NOT leak into the friends list.
    assert str(OPPONENT) not in ids


@pytest.mark.asyncio
async def test_player_profile_404_for_non_friend(seeded, client) -> None:
    resp = await client.get(f"/api/players/{OPPONENT}")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_player_profile_includes_aggregates(seeded, client) -> None:
    resp = await client.get(f"/api/players/{FRIEND_A}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["steam_id"] == str(FRIEND_A)
    # A played 2 matches: won match 1, lost match 2. win_percent = 50.
    assert data["key_stats"]["matches_played"] == 2
    assert data["key_stats"]["wins"] == 1
    assert data["key_stats"]["losses"] == 1
    assert data["key_stats"]["win_percent"] == pytest.approx(50.0)
    # Recent matches present, ordered newest-first.
    assert len(data["recent_matches"]) == 2
    assert data["recent_matches"][0]["map"] == "de_mirage"
    assert data["recent_matches"][0]["won"] is True
    assert data["recent_matches"][1]["won"] is False
    # B is a teammate-with-A on match 1 → synergy row present.
    teammate_ids = {row["teammate_steam_id"] for row in data["synergy"]}
    assert str(FRIEND_B) in teammate_ids


@pytest.mark.asyncio
async def test_player_profile_window_filters(seeded, client) -> None:
    """`since=` 7 days ago should exclude the 20-day-old match."""
    since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    resp = await client.get(f"/api/players/{FRIEND_A}", params={"since": since})
    assert resp.status_code == 200
    data = resp.json()
    assert data["since"] is not None
    assert data["until"] is None
    assert data["key_stats"]["matches_played"] == 1  # only match 1 inside 7d
    assert data["key_stats"]["wins"] == 1


@pytest.mark.asyncio
async def test_player_profile_full_payload_shape(seeded, client) -> None:
    """Every new top-level field is present and well-typed."""
    resp = await client.get(f"/api/players/{FRIEND_A}")
    assert resp.status_code == 200
    data = resp.json()

    for required in (
        "key_stats",
        "side_split",
        "personal_bests",
        "entry_trade_clutch",
        "top_weapons",
        "hit_groups",
        "highlight_tally",
        "map_breakdown",
        "top_highlights",
        "top_lowlights",
        "trend",
        "synergy",
    ):
        assert required in data, f"missing field {required}"

    # personal_bests carries the canonical 10-row record list — exact set may
    # evolve, but the keys we ship must be present so the UI can render them.
    pb_keys = {row["key"] for row in data["personal_bests"]["rows"]}
    assert {
        "most_kills",
        "most_deaths",
        "highest_adr",
        "highest_rating",
        "most_multi_kill_rounds",
        "most_clutches_won",
        "highest_util_damage",
        "most_opening_kills",
        "longest_kill",
        "highest_damage_round",
        "biggest_clutch",
    } <= pb_keys


@pytest.mark.asyncio
async def test_player_profile_side_split_null_without_per_side_data(seeded, client) -> None:
    """Seed match has no per-side counters → side_split is null, UI renders dashes."""
    resp = await client.get(f"/api/players/{FRIEND_A}")
    data = resp.json()
    assert data["side_split"] is None


@pytest.mark.asyncio
async def test_player_profile_hit_groups_empty_without_damages(seeded, client) -> None:
    """No damage rows seeded for FRIEND_A → hit_groups is []."""
    resp = await client.get(f"/api/players/{FRIEND_A}")
    data = resp.json()
    assert data["hit_groups"] == []


@pytest.mark.asyncio
async def test_player_profile_biggest_clutch_falls_back_to_bucket(seeded, client) -> None:
    """No clutch_1v2_won highlight in seed (only multi_3k + clutch_1v2_won
    highlight type IS present), but personal-bests fallback still resolves —
    the biggest_clutch row should be non-empty."""
    resp = await client.get(f"/api/players/{FRIEND_A}")
    data = resp.json()
    rows_by_key = {r["key"]: r for r in data["personal_bests"]["rows"]}
    biggest = rows_by_key["biggest_clutch"]
    # Seeded HighlightCandidate has clutch_1v2_won with significance=70, so
    # the highlight path resolves and the value_display reflects the bucket.
    assert biggest["value_display"] != "—"
    assert "1v2" in biggest["value_display"]


@pytest.mark.asyncio
async def test_player_profile_top_weapons_with_kill(seeded, client) -> None:
    """FRIEND_A has one ak47 kill in seed; top_weapons should surface it."""
    resp = await client.get(f"/api/players/{FRIEND_A}")
    data = resp.json()
    weapons = {w["weapon"]: w for w in data["top_weapons"]}
    assert "ak47" in weapons
    assert weapons["ak47"]["kills"] == 1
    # 1 kill with headshot=True → 100% HS
    assert weapons["ak47"]["hs_percent"] == pytest.approx(100.0)
    # No damage rows seeded → avg_damage is null (renders as em-dash in UI)
    assert weapons["ak47"]["avg_damage"] is None


@pytest.mark.asyncio
async def test_player_profile_highlight_tally_counts_and_ratio(seeded, client) -> None:
    """Tally split: FRIEND_A has 1 multi_3k + 1 clutch_1v2_won (both positive),
    zero lowlights → ratio is None."""
    resp = await client.get(f"/api/players/{FRIEND_A}")
    data = resp.json()
    tally = data["highlight_tally"]
    assert tally["positive_total"] == 2
    assert tally["lowlight_total"] == 0
    assert tally["polarity_ratio"] is None
    types = {row["type"]: row["count"] for row in tally["positive"]}
    assert types == {"multi_3k": 1, "clutch_1v2_won": 1}


@pytest.mark.asyncio
async def test_player_profile_top_highlights(seeded, client) -> None:
    """A's highlights show up; opponents and non-A friends don't."""
    resp = await client.get(f"/api/players/{FRIEND_A}")
    data = resp.json()
    # Top highlights and lowlights are split by polarity at the API.
    types = [h["type"] for h in data["top_highlights"]]
    types += [h["type"] for h in data["top_lowlights"]]
    assert "multi_3k" in types
    assert "clutch_1v2_won" in types
    # Bobo's "opening_kill" highlight should NOT appear on A's profile.
    assert "opening_kill" not in types


@pytest.mark.asyncio
async def test_leaderboard_default_metric(seeded, client) -> None:
    """Default metric is rating_hltv with min_matches=5 — A and B each have 1
    match in seed, so the default returns an empty leaderboard. Loosen
    min_matches to verify the wiring."""
    resp = await client.get("/api/leaderboard?min_matches=1")
    assert resp.status_code == 200
    data = resp.json()
    assert data["metric"] == "rating_hltv"
    assert data["since"] is None and data["until"] is None  # all-time default
    rows = data["rows"]
    # A has rating 1.34, B has 0.95, C has no stats → ranked A, B (or A, B with C dropped).
    by_id = {r["steam_id"]: r for r in rows}
    assert by_id[str(FRIEND_A)]["rank"] == 1
    assert by_id[str(FRIEND_A)]["metric_value"] == pytest.approx(1.34, rel=1e-3)


@pytest.mark.asyncio
async def test_leaderboard_min_matches_filter(seeded, client) -> None:
    """Setting min_matches=5 with only 1 stat-row per player returns no rows."""
    resp = await client.get("/api/leaderboard?min_matches=5")
    assert resp.status_code == 200
    assert resp.json()["rows"] == []


@pytest.mark.asyncio
async def test_leaderboard_map_filter(seeded, client) -> None:
    """Filtering by map restricts the aggregation domain."""
    resp = await client.get("/api/leaderboard?min_matches=1&map=de_mirage")
    rows = resp.json()["rows"]
    # A and B played mirage. C didn't.
    ids = {r["steam_id"] for r in rows}
    assert ids == {str(FRIEND_A), str(FRIEND_B)}


@pytest.mark.asyncio
async def test_leaderboard_map_filter_bare_slug(seeded, client) -> None:
    """The UI sends bare slugs ('mirage'); awpy stores the de_-prefixed form
    ('de_mirage'). The filter must accept either case-insensitively."""
    resp = await client.get("/api/leaderboard?min_matches=1&map=mirage")
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    ids = {r["steam_id"] for r in rows}
    # Same set as the de_-prefixed query above.
    assert ids == {str(FRIEND_A), str(FRIEND_B)}


@pytest.mark.asyncio
async def test_leaderboard_friends_filter(seeded, client) -> None:
    """`?friends=` restricts the ranking to the provided SteamID64 subset."""
    resp = await client.get(f"/api/leaderboard?min_matches=1&friends={FRIEND_A},{FRIEND_B}")
    assert resp.status_code == 200
    data = resp.json()
    ids = {r["steam_id"] for r in data["rows"]}
    assert ids == {str(FRIEND_A), str(FRIEND_B)}
    assert data["friends"] == [str(FRIEND_A), str(FRIEND_B)]


@pytest.mark.asyncio
async def test_leaderboard_since_until_range(seeded, client) -> None:
    """An explicit since/until window narrows to matches in that range."""
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=10)).isoformat()
    until = now.isoformat()
    resp = await client.get(
        "/api/leaderboard",
        params={"min_matches": 1, "since": since, "until": until},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["since"] is not None and data["until"] is not None
    # Only match 1 (2d old) falls in this window; match 2 (20d old) does not.
    # C played only match 2 → dropped. A and B played match 1.
    ids = {r["steam_id"] for r in data["rows"]}
    assert str(FRIEND_C) not in ids
    assert str(FRIEND_A) in ids
