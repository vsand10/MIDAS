# Trending stocks for the Search screen, overall and by sector (SEARCH-02)
#
# Alpha Vantage has no "stocks in a sector" endpoint, so each sector has a
# short list of popular stocks below. We fetch their real quotes and rank them
# by how much they moved today (biggest move first, up or down).
# Edit SECTOR_STOCKS to change which stocks each chip covers.

import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from app.services.alphavantage import DataUnavailableError, av_get, to_float

SECTOR_STOCKS: dict[str, list[tuple[str, str]]] = {
    "Tech": [
        ("AAPL", "Apple Inc."),
        ("MSFT", "Microsoft Corp."),
        ("NVDA", "NVIDIA Corp."),
        ("GOOGL", "Alphabet Inc."),
        ("META", "Meta Platforms Inc."),
        ("AMZN", "Amazon.com Inc."),
        ("TSLA", "Tesla Inc."),
        ("AVGO", "Broadcom Inc."),
        ("AMD", "Advanced Micro Devices"),
        ("CRM", "Salesforce Inc."),
    ],
    "Energy": [
        ("XOM", "Exxon Mobil Corp."),
        ("CVX", "Chevron Corp."),
        ("COP", "ConocoPhillips"),
        ("EOG", "EOG Resources"),
        ("SLB", "Schlumberger"),
        ("OXY", "Occidental Petroleum"),
        ("PSX", "Phillips 66"),
        ("MPC", "Marathon Petroleum"),
        ("FSLR", "First Solar"),
        ("ENPH", "Enphase Energy"),
    ],
    "Finance": [
        ("JPM", "JPMorgan Chase & Co."),
        ("BAC", "Bank of America"),
        ("WFC", "Wells Fargo"),
        ("GS", "Goldman Sachs"),
        ("MS", "Morgan Stanley"),
        ("C", "Citigroup"),
        ("V", "Visa Inc."),
        ("MA", "Mastercard"),
        ("AXP", "American Express"),
        ("SCHW", "Charles Schwab"),
    ],
    "Health": [
        ("UNH", "UnitedHealth Group"),
        ("LLY", "Eli Lilly"),
        ("JNJ", "Johnson & Johnson"),
        ("ABBV", "AbbVie Inc."),
        ("MRK", "Merck & Co."),
        ("PFE", "Pfizer Inc."),
        ("TMO", "Thermo Fisher Scientific"),
        ("ISRG", "Intuitive Surgical"),
        ("AMGN", "Amgen Inc."),
        ("CVS", "CVS Health"),
    ],
}
SECTORS = ["All", *SECTOR_STOCKS]

# How fresh the prices are. Set ALPHA_VANTAGE_ENTITLEMENT in backend/.env:
#   realtime -> live prices (your plan must include "Realtime US Market Data")
#   delayed  -> 15-minute delayed prices
#   (empty)  -> the last closing price, Alpha Vantage's default
ENTITLEMENT = os.getenv("ALPHA_VANTAGE_ENTITLEMENT", "").strip().lower()

QUOTE_TTL_SECONDS = 120  # reuse a quote for 2 minutes before fetching it again
MAX_PARALLEL_REQUESTS = 5  # one-at-a-time quotes are fetched a few at once
BULK_RETRY_SECONDS = 3600  # if bulk quotes are refused, don't retry for an hour

_quote_cache: dict[str, tuple[float, dict]] = {}
_bulk_disabled_until = 0.0
_sector_of = {sym: sector for sector, stocks in SECTOR_STOCKS.items() for sym, _ in stocks}
_name_of = {sym: name for stocks in SECTOR_STOCKS.values() for sym, name in stocks}


def get_trending(sector: str = "All", limit: int = 10) -> dict:
    """The stocks in a sector (or all sectors) that moved the most today.

    Returns {"sector", "freshness", "asOf", "stocks": [{symbol, name, sector,
    price, change, changePercent}]}. Raises DataUnavailableError when no
    quote could be loaded at all.
    """
    if sector not in SECTORS:
        raise ValueError(f"Unknown sector: {sector}")
    if sector == "All":
        symbols = [sym for stocks in SECTOR_STOCKS.values() for sym, _ in stocks]
    else:
        symbols = [sym for sym, _ in SECTOR_STOCKS[sector]]

    quotes = _get_quotes(symbols)
    if not quotes:
        raise DataUnavailableError("No quotes available for trending stocks")

    stocks = [
        {
            "symbol": sym,
            "name": _name_of[sym],
            "sector": _sector_of[sym],
            "price": q["price"],
            "change": q["change"],
            "changePercent": q["changePercent"],
        }
        for sym, q in quotes.items()
    ]
    stocks.sort(key=lambda s: abs(s["changePercent"]), reverse=True)

    days = [q["day"] for q in quotes.values() if q.get("day")]
    return {
        "sector": sector,
        "freshness": ENTITLEMENT if ENTITLEMENT in ("realtime", "delayed") else "close",
        "asOf": max(days) if days else None,
        "stocks": stocks[:limit],
    }


# ------------------------------------------------------------------
# Quotes: cached per symbol, so "All" reuses what the sector chips loaded
# ------------------------------------------------------------------


def get_quotes(symbols: list[str]) -> dict[str, dict]:
    """Quotes for any symbols, built exactly like the Trending list: {symbol: {price, change,
    changePercent, day}}. Symbols that cannot be quoted are left out. The Search results,
    Recent Searches and Watchlist prices use this too, so a stock shows the same numbers on
    every screen."""
    return _get_quotes(symbols)


def _get_quotes(symbols: list[str]) -> dict[str, dict]:
    now = time.time()
    found = {}
    missing = []
    for sym in symbols:
        hit = _quote_cache.get(sym)
        if hit and hit[0] > now:
            found[sym] = hit[1]
        else:
            missing.append(sym)

    if missing:
        fetched = _fetch_quotes(missing)
        expires = time.time() + QUOTE_TTL_SECONDS
        for sym, quote in fetched.items():
            _quote_cache[sym] = (expires, quote)
        found.update(fetched)

    # Keep the order stable; ranking happens in get_trending
    return {sym: found[sym] for sym in symbols if sym in found}


def _fetch_quotes(symbols: list[str]) -> dict[str, dict]:
    global _bulk_disabled_until

    # Live prices: one request for up to 100 stocks
    if ENTITLEMENT == "realtime" and time.time() >= _bulk_disabled_until:
        try:
            quotes = _fetch_bulk(symbols)
            if quotes:
                return quotes
        except DataUnavailableError:
            pass
        _bulk_disabled_until = time.time() + BULK_RETRY_SECONDS

    # Otherwise one request per stock, a few at a time
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_REQUESTS) as pool:
        results = pool.map(_safe_fetch_one, symbols)
    return {sym: q for sym, q in zip(symbols, results, strict=True) if q}


def _safe_fetch_one(symbol: str) -> dict | None:
    """One stock's quote, or None if it can't be loaded (that stock is just skipped)."""
    try:
        return _fetch_one(symbol)
    except DataUnavailableError:
        return None


# ------------------------------------------------------------------
# The only two functions that talk to Alpha Vantage. Tests replace them.
# ------------------------------------------------------------------


def _fetch_one(symbol: str) -> dict | None:
    params = {"symbol": symbol}
    if ENTITLEMENT in ("realtime", "delayed"):
        params["entitlement"] = ENTITLEMENT
    data = av_get("GLOBAL_QUOTE", **params)
    return parse_global_quote(data)


def _fetch_bulk(symbols: list[str]) -> dict[str, dict]:
    data = av_get("REALTIME_BULK_QUOTES", symbol=",".join(symbols[:100]))
    return parse_bulk_quotes(data)


# ------------------------------------------------------------------
# Turning Alpha Vantage's replies into {price, change, changePercent, day}
# ------------------------------------------------------------------


def parse_global_quote(data: dict) -> dict | None:
    """GLOBAL_QUOTE reply -> quote. The key can carry a suffix with entitlement,
    e.g. "Global Quote - DATA DELAYED BY 15 MINUTES", so match its start."""
    raw = next(
        (
            value
            for key, value in (data or {}).items()
            if key.startswith("Global Quote") and isinstance(value, dict)
        ),
        None,
    )
    if not raw:
        return None
    return _make_quote(
        price=raw.get("05. price"),
        change=raw.get("09. change"),
        change_percent=raw.get("10. change percent"),
        previous_close=raw.get("08. previous close"),
        day=raw.get("07. latest trading day"),
    )


def parse_bulk_quotes(data: dict) -> dict[str, dict]:
    """REALTIME_BULK_QUOTES reply -> {symbol: quote}."""
    quotes = {}
    for row in (data or {}).get("data") or []:
        if not isinstance(row, dict) or not row.get("symbol"):
            continue
        quote = _make_quote(
            price=row.get("close", row.get("price")),
            change=row.get("change"),
            change_percent=row.get("change_percent"),
            previous_close=row.get("previous_close"),
            day=str(row.get("timestamp") or "")[:10] or None,
        )
        if quote:
            quotes[str(row["symbol"]).upper()] = quote
    return quotes


def _make_quote(price, change, change_percent, previous_close, day) -> dict | None:
    price = to_float(price)
    if price is None or price <= 0:
        return None
    change = to_float(change)
    previous_close = to_float(previous_close)
    if change is None and previous_close:
        change = price - previous_close
    percent = to_float(str(change_percent).rstrip("%")) if change_percent is not None else None
    if percent is None and change is not None and previous_close:
        percent = change / previous_close * 100
    if change is None or percent is None:
        return None
    return {
        "price": round(price, 2),
        "change": round(change, 2),
        "changePercent": round(percent, 2),
        "day": _valid_day(day),
    }


def _valid_day(value) -> str | None:
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").replace(tzinfo=UTC).date().isoformat()
    except ValueError:
        return None