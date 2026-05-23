"""Inhouse league domain modules.

Everything in this package is the seam between FastAPI/SQLAlchemy on one
side and Kubernetes/RCON/matchzy on the other:

* ``server_lifecycle`` — patches the cs2-server Deployment scale 0↔1
  via the k8s API and waits for matchzy health.
* ``rcon`` — Source RCON client used to push ``matchzy_loadmatch_url``.
* ``matchzy_config`` — builds the matchzy match-config JSON from a
  lobby row.
* ``webhook_auth`` / ``config_token`` — HMAC validation for the two
  signed channels (matchzy → backend webhooks and matchzy → backend
  config-fetch).
* ``balance`` — pure 10-player partition minimising rating delta.
* ``rating`` — pure ELO maths with score-margin bonus (design D8).
"""

from __future__ import annotations
