"""Fill the on-demand cs2-server with bots for solo end-to-end testing.

Invoked via ``make inhouse-bots`` from the project root, which kubectl-cp's
this file into the api Pod and runs it there (the api Pod has the
``app.inhouse.rcon`` module + ``CS2_RCON_PASSWORD`` env handy).

What this does
--------------
1. Sets cvars so the engine permits unbalanced teams and bot fill.
2. Adds 5 T-side + 4 CT-side bots — you (the human) are the 10th slot.

Caveats
-------
* matchzy in MATCH mode may auto-kick bots once the loadmatch_url config
  is in flight. This script is for warmup/connectivity testing. To drive
  the full pipeline (series_start → series_end → demo upload), you also
  need either a second human OR matchzy admin ``.forceready`` /
  ``.start``, because matchzy requires ≥1 ready *human* per team and
  bots don't type chat commands.
* Run this AFTER cs2-server is Ready (lobby launched, RCON answering).
"""

from __future__ import annotations

from app.inhouse.rcon import RconClient
from app.settings import get_settings


T_BOTS = 5
CT_BOTS = 4


def main() -> None:
    s = get_settings()
    if not s.cs2_rcon_password:
        raise SystemExit("CS2_RCON_PASSWORD is empty — set it in .env first")

    setup_cvars = [
        "bot_quota_mode fill",
        "bot_join_after_player 0",
        "mp_autoteambalance 0",
        "mp_limitteams 0",
        f"bot_quota {T_BOTS + CT_BOTS}",
    ]
    adds = ["bot_add t"] * T_BOTS + ["bot_add ct"] * CT_BOTS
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
        f"\ndone — added {T_BOTS} T-side + {CT_BOTS} CT-side bots. "
        f"Connect with `connect <CS2_PUBLIC_HOST>:27015;password \"<lobby.server_password>\"`."
    )


if __name__ == "__main__":
    main()
