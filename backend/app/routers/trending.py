"""Trending stocks for the Search screen (SEARCH-02).

    GET /api/market/trending?sector=Tech&limit=10
    sector: All | Tech | Energy | Finance | Health   (default All)

    reply: {"sector": "Tech",
            "freshness": "realtime" | "delayed" | "close",
            "asOf": "2026-11-28" | null,
            "stocks": [{"symbol", "name", "sector", "price", "change", "changePercent"}]}
"""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from app.services.alphavantage import DataUnavailableError
from app.services.trending_service import get_trending

router = APIRouter(prefix="/api/market", tags=["market"])


@router.get("/trending")
def trending(
    sector: Literal["All", "Tech", "Energy", "Finance", "Health"] = "All",
    limit: int = Query(10, ge=1, le=40),
) -> dict:
    try:
        return get_trending(sector, limit)
    except DataUnavailableError as err:
        raise HTTPException(
            status_code=503, detail="Stock prices aren't available right now. Please try again."
        ) from err