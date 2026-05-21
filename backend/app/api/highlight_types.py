"""Highlight type registry endpoint.

  GET /api/highlight-types

Returns the static catalog of highlight types — one entry per
``HighlightType`` enum member, including the human label and one-sentence
description used by the frontend for chips + tooltips. The response is
identical for every request and is safe to cache for the lifetime of the
backend container; the frontend caches it via React Query.
"""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.analysis.highlights.types import META
from app.schemas.highlight_types import HighlightTypeRead, HighlightTypesResponse

router = APIRouter(prefix="/api/highlight-types", tags=["highlight-types"])

# Cache for 1 hour at intermediaries (e.g. reverse proxies); the data only
# changes when the backend is redeployed.
_CACHE_HEADER = "public, max-age=3600"


@router.get("")
async def get_highlight_types(response: Response) -> HighlightTypesResponse:
    response.headers["Cache-Control"] = _CACHE_HEADER
    return HighlightTypesResponse(
        types=[
            HighlightTypeRead(
                key=meta.key.value,
                label=meta.label,
                description=meta.description,
                polarity=meta.polarity,
                base_score=meta.base_score,
            )
            for meta in META.values()
        ],
    )
