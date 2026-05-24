"""Fill the on-demand cs2-server with bots for solo end-to-end testing.

Invoked via ``make inhouse-bots`` from the project root, which kubectl-cp's
this file into the api Pod and runs it there (the api Pod has the
``app.inhouse.rcon`` module + ``CS2_RCON_PASSWORD`` env handy).

What this does
--------------
1. Sets cvars so the engine permits unbalanced teams and bot fill.
2. Adds ``--t`` T-side + ``--ct`` CT-side bots (defaults 5 / 4 — you are
   the 10th slot on CT, making a 5v5 with Team A=T, Team B=CT).

Caveats
-------
* Run this AFTER cs2-server is Ready (lobby launched, RCON answering).
* Bots fill seats but don't type ``.ready``. Pair with the admin
  ``.start`` chat command (granted by ``MATCHZY_ADMIN_STEAMIDS`` →
  ``@css/root``) to force-start regardless of the team-ready quorum.
* matchzy runs ``bot_kick;bot_quota 0`` twice in a lobby's lifetime:
  at warmup start (before you connect, harmless) and at the
  warmup→live transition (right after the knife round). Re-running
  ``make inhouse-bots`` AFTER the live transition is safe — matchzy
  doesn't kick bots per-round. See README.md → "Path A" for the full
  solo-pipeline recipe.
"""

from __future__ import annotations

import argparse

from app.inhouse.rcon import RconClient
from app.settings import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("t", type=int, nargs="?", default=5, help="T-side bot count (default: 5)")
    parser.add_argument("ct", type=int, nargs="?", default=4, help="CT-side bot count (default: 4)")
    args = parser.parse_args()

    if args.t < 0 or args.ct < 0:
        raise SystemExit("bot counts must be non-negative")

    s = get_settings()
    if not s.cs2_rcon_password:
        raise SystemExit("CS2_RCON_PASSWORD is empty — set it in .env first")

    setup_cvars = [
        "bot_quota_mode fill",
        "bot_join_after_player 0",
        "mp_autoteambalance 0",
        "mp_limitteams 0",
        f"bot_quota {args.t + args.ct}",
    ]
    adds = ["bot_add t"] * args.t + ["bot_add ct"] * args.ct
    # Semicolon-batch everything into a single RCON exec. Source's console
    # parses `cmd1;cmd2` as two console invocations, and one round-trip is
    # both faster than 14 and dodges any per-exec packet-ordering subtleties
    # in the RCON multi-packet response protocol.
    batched = "; ".join(setup_cvars + adds)

    with RconClient(
        s.cs2_rcon_service_host, s.cs2_rcon_port, s.cs2_rcon_password
    ) as rcon:
        print(f"> {batched}")
        out = rcon.exec(batched).strip()
        if out:
            print(out)

    print(
        f"\ndone — added {args.t} T-side + {args.ct} CT-side bots. "
        f"Connect with `connect <CS2_PUBLIC_HOST>:27015` (no password — matchzy "
        f"gates by SteamID roster; you must be on the loaded match roster)."
    )


if __name__ == "__main__":
    main()
