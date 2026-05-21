"""Badge type registry endpoint.

  GET /api/badge-types

Returns the static catalog of player badges. Identical for every request,
safe to cache for the backend container's lifetime. Frontend caches via
React Query.
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.analysis.badges import META
from app.schemas.badges import BadgeRead, BadgeTypesResponse

router = APIRouter(prefix="/api/badge-types", tags=["badge-types"])

_CACHE_HEADER = "public, max-age=3600"


@router.get("")
async def get_badge_types(response: Response) -> BadgeTypesResponse:
    response.headers["Cache-Control"] = _CACHE_HEADER
    return BadgeTypesResponse(
        types=[
            BadgeRead(
                key=meta.key.value,
                label=meta.label,
                description=meta.description,
                polarity=meta.polarity,
            )
            for meta in META.values()
        ],
    )
