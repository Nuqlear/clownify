"""Build the matchzy match-config JSON for a lobby.

The cs2-server fetches this over HTTP after we RCON
``matchzy_loadmatch_url <url>`` (design D4). The shape follows the
matchzy plugin docs — keep this module in lockstep with the matchzy
version pinned in ``cs2-server/Dockerfile``.

Team labels are positional ("Team A" / "Team B"); we do not store
per-lobby names (see the design discussion under task 1.3).
"""

from __future__ import annotations

from typing import Any, Mapping


def build_matchzy_config(
    *,
    matchzy_matchid: str,
    map_name: str,
    team_a_player_ids: list[int],
    team_b_player_ids: list[int],
    player_display_names: Mapping[int, str],
    event_webhook_url: str,
    demo_webhook_url: str,
    webhook_secret: str,
    webhook_auth_header: str,
) -> dict[str, Any]:
    """Return a matchzy match-config dict ready for ``json.dumps``.

    ``player_display_names`` maps every SteamID in both rosters to the
    name matchzy should show on the scoreboard. Missing names fall back
    to ``str(steam_id)`` so the config still validates.

    Both webhook URLs point at the api Pod's matchzy webhook endpoints.
    Auth is a static token: matchzy 0.8.15 doesn't sign bodies, only
    appends a single header KV per cvar pair. We funnel events and demo
    upload through the same ``webhook_auth_header`` carrying
    ``webhook_secret``; the api handler compares constant-time.
    """
    return {
        "matchid": matchzy_matchid,
        "num_maps": 1,
        "maplist": [map_name],
        "map_sides": ["knife"],
        "skip_veto": True,
        "players_per_team": 5,
        "min_players_to_ready": 1,
        # Both webhook URLs ride through the `cvars` block. matchzy 0.8.15's
        # LoadMatchFromJSON (MatchManagement.cs) does NOT deserialize the JSON
        # into MatchConfig directly — it constructs a fresh MatchConfig and
        # calls GetOptionalMatchValues, which never inspects a top-level
        # `remote_log_url` field. The only ingestion paths are the
        # `matchzy_remote_log_url` / `matchzy_demo_upload_url` cvars (via
        # console or this cvars block). A top-level `remote_log_url` is
        # silently dropped — the symptom is matchzy boots a match but never
        # POSTs `series_start` to remote_log_url, leaving the lobby stuck at
        # status='pending' indefinitely.
        "cvars": {
            "matchzy_remote_log_url": event_webhook_url,
            "matchzy_remote_log_header_key": webhook_auth_header,
            "matchzy_remote_log_header_value": webhook_secret,
            "matchzy_demo_upload_url": demo_webhook_url,
            "matchzy_demo_upload_header_key": webhook_auth_header,
            "matchzy_demo_upload_header_value": webhook_secret,
            # Voice policy: all-talk while alive; the dead talk to their own
            # team only. Living players hear both teams (sv_talk_enemy_living).
            # A dead player still reaches his own living teammates (sv_deadtalk)
            # and dead teammates (always), but never the enemy
            # (sv_talk_enemy_dead 0 — voice doesn't relay, so even with living
            # all-talk on, the enemy can't hear a dead player). sv_full_alltalk
            # is deliberately left at its 0 default — it overrides all three
            # and would let the dead talk to everyone.
            "sv_talk_enemy_living": "1",
            "sv_talk_enemy_dead": "0",
            "sv_deadtalk": "1",
        },
        # Side assignment: matchzy defaults team1 → CT and team2 → T
        # (Utility.cs:464-465 + :729 in matchzy 0.8.15). We pack Team A's
        # roster into the team2 slot so Team A starts on the T side and
        # Team B starts on CT. The knife round can still swap them, but
        # the initial connect places each player on the side our codebase
        # has assumed all along (`side_start === "T"` → Team A in
        # InhouseMatchHeader; `ChangeBasePlayerTeamAndPendingTeam=2` for
        # Team A in cs2-server logs). Without this swap, the cs2-server
        # joins Team A to CT, which contradicts every downstream consumer.
        "team1": {
            "name": "Team B",
            "players": {
                str(sid): player_display_names.get(sid, str(sid)) for sid in team_b_player_ids
            },
        },
        "team2": {
            "name": "Team A",
            "players": {
                str(sid): player_display_names.get(sid, str(sid)) for sid in team_a_player_ids
            },
        },
    }


__all__ = ["build_matchzy_config"]
