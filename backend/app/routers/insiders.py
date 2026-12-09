# API route for insider activity (INSIDER-01)

import re

from fastapi import APIRouter, Depends, HTTPException

from app.deps import get_current_user
from app.services import insider_service
from app.services.alphavantage import DataUnavailableError

# Every route in this file requires a logged-in user
router = APIRouter(
    prefix="/api/stocks",
    tags=["insiders"],
    dependencies=[Depends(get_current_user)],
)

# Letters, digits and . - ^ = (for symbols like BRK-B), up to 15 characters
SYMBOL_PATTERN = re.compile(r"[A-Z0-9.\-^=]{1,15}")


@router.get("/{symbol}/insiders")
def stock_insiders(symbol: str):
    """Insider buys and sells for the last 90 days, newest first, with a one-line signal."""
    clean = symbol.strip().upper()
    if not SYMBOL_PATTERN.fullmatch(clean):
        raise HTTPException(status_code=400, detail="Invalid stock symbol")
    try:
        return insider_service.get_insiders(clean)
    except DataUnavailableError as err:
        raise HTTPException(
            status_code=502, detail="Insider activity is unavailable right now"
        ) from err
