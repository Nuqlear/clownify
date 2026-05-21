"""DEPRECATED — re-export shim. Import from ``app.analysis.parsing.*`` instead.
Removed in commit 11.
"""

from __future__ import annotations

from app.analysis.parsing.awpy_loader import parse_demo
from app.analysis.parsing.flashes import enrich_flashes
from app.analysis.parsing.parsed_demo import EXTRA_PLAYER_PROPS, ParsedDemo
from app.analysis.parsing.premier import (
    PremierRatingProbe,
    read_match_type,
    read_premier_ratings,
)

__all__ = [
    "EXTRA_PLAYER_PROPS",
    "ParsedDemo",
    "PremierRatingProbe",
    "enrich_flashes",
    "parse_demo",
    "read_match_type",
    "read_premier_ratings",
]
