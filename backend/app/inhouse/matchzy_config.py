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
) -> dict[str, Any]:
    """Return a matchzy match-config dict ready for ``json.dumps``.

    ``player_display_names`` maps every SteamID in both rosters to the
    name matchzy should show on the scoreboard. Missing names fall back
    to ``str(steam_id)`` so the config still validates.

    The webhook URLs both point at the api Pod's matchzy webhook
    endpoints; both endpoints authenticate via shared HMAC (design D5).
    """
    return {
        "matchid": matchzy_matchid,
        "num_maps": 1,
        "maplist": [map_name],
        "map_sides": ["knife"],
        "skip_veto": True,
        "players_per_team": 5,
        "min_players_to_ready": 1,
        # matchzy event + demo webhook URLs. The matchzy plugin POSTs to
        # these with the X-Matchzy-Signature / X-Matchzy-Timestamp
        # headers we verify in webhook_auth.verify().
        "cvars": {
            "matchzy_event_url": event_webhook_url,
            "matchzy_demo_upload_url": demo_webhook_url,
        },
        "team1": {
            "name": "Team A",
            "players": {
                str(sid): player_display_names.get(sid, str(sid))
                for sid in team_a_player_ids
            },
        },
        "team2": {
            "name": "Team B",
            "players": {
                str(sid): player_display_names.get(sid, str(sid))
                for sid in team_b_player_ids
            },
        },
    }


__all__ = ["build_matchzy_config"]
