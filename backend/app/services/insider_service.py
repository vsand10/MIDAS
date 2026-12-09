# Insider activity for one stock (INSIDER-01): recent open-market buys and sells by
# company insiders, plus a one-line signal. Data comes from Alpha Vantage's
# INSIDER_TRANSACTIONS, which reports SEC Form 4 filings.

from datetime import UTC, date, datetime, timedelta

from app.services.alphavantage import TTLCache, av_get, to_float

LOOKBACK_DAYS = 90
MAX_TRANSACTIONS = 25  # rows sent to the screen, newest first
INSIDER_TTL_SECONDS = 4 * 3600  # filings arrive a few times a day, so 4 hours is fresh enough
STRONG_RATIO = 2.0  # one side must be at least this many times the other to call a direction

# SEC transaction codes. Only P and S are real buy and sell decisions. The other codes
# (A grants, M option exercises, F tax payments, G gifts...) are mostly pay and paperwork.
BUY_CODE = "P"  # open-market or private purchase
SELL_CODE = "S"  # open-market or private sale
TYPE_BY_CODE = {BUY_CODE: "buy", SELL_CODE: "sell"}

_cache = TTLCache()


def _fetch_raw(symbol: str) -> list:
    """The INSIDER_TRANSACTIONS rows for the last LOOKBACK_DAYS (and a little more)."""
    since = (datetime.now(UTC).date() - timedelta(days=LOOKBACK_DAYS + 7)).isoformat()
    data = av_get("INSIDER_TRANSACTIONS", symbol=symbol, **{"from": since})
    rows = data.get("data")
    return rows if isinstance(rows, list) else []


def _parse_day(value) -> date | None:
    try:
        return datetime.strptime(str(value or "").strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _in_window(raw, oldest: date) -> bool:
    """True if this raw row (of any transaction code) is dated inside the window."""
    day = _parse_day(raw.get("transaction_date")) if isinstance(raw, dict) else None
    return day is not None and day >= oldest


def _clean_name(value) -> str:
    """"COOK TIMOTHY D" -> "Cook Timothy D"."""
    return " ".join(str(value or "").split()).title()


def normalize_transaction(raw) -> dict | None:
    """One Alpha Vantage row -> {name, title, type, date, shares, price, value}, or None.

    None for rows that are not an open-market buy or sale, or that have no usable
    date, name or share count.
    """
    if not isinstance(raw, dict):
        return None
    code = str(raw.get("acquisition_or_disposal") or "").strip().upper()[:1]
    kind = TYPE_BY_CODE.get(code)
    day = _parse_day(raw.get("transaction_date"))
    name = _clean_name(raw.get("executive"))
    shares = to_float(raw.get("shares"))
    if not kind or day is None or not name or not shares or shares <= 0:
        return None
    price = to_float(raw.get("share_price"))
    price = price if price and price > 0 else None
    return {
        "name": name,
        "title": " ".join(str(raw.get("executive_title") or "").split()),
        "type": kind,
        "date": day.isoformat(),
        "shares": round(shares),
        "price": None if price is None else round(price, 2),
        "value": None if price is None else round(shares * price),
    }


def summarize(transactions: list[dict], filings: int | None = None) -> dict:
    """Counts, totals and a signal ("buying", "selling", "mixed" or "none") for the rows.

    `filings` is how many insider filings of any kind were found in the window. It only
    changes the wording when there are no buys or sells: no filings at all (some tickers
    have no recent data), or filings that are only grants, gifts and the like.
    """
    headline = f"No open-market insider buys or sells in the last {LOOKBACK_DAYS} days"
    if filings == 0:
        headline = f"No insider filings found for this ticker in the last {LOOKBACK_DAYS} days"
    summary = {"signal": "none", "headline": headline}
    for kind in ("buy", "sell"):
        rows = [t for t in transactions if t["type"] == kind]
        summary[f"{kind}Insiders"] = len({t["name"] for t in rows})
        summary[f"{kind}Transactions"] = len(rows)
        summary[f"{kind}Value"] = sum(t["value"] or 0 for t in rows)

    buys, sells = summary["buyInsiders"], summary["sellInsiders"]
    if not buys and not sells:
        return summary

    buy_value, sell_value = summary["buyValue"], summary["sellValue"]
    if not sells:
        summary["signal"] = "buying"
    elif not buys:
        summary["signal"] = "selling"
    elif buy_value >= STRONG_RATIO * sell_value:
        summary["signal"] = "buying"
    elif sell_value >= STRONG_RATIO * buy_value:
        summary["signal"] = "selling"
    else:
        summary["signal"] = "mixed"

    parts = []
    if buys:
        parts.append(f"{buys} {'insider' if buys == 1 else 'insiders'} bought")
    if sells:
        parts.append(f"{sells} sold")
    summary["headline"] = f"{' and '.join(parts)} in the last {LOOKBACK_DAYS} days"
    return summary


def get_insiders(symbol: str) -> dict:
    """{"symbol", "days", "summary", "transactions"} for the last 90 days.

    Raises DataUnavailableError if Alpha Vantage can not be reached.
    """
    symbol = symbol.upper()

    def load() -> dict:
        oldest = datetime.now(UTC).date() - timedelta(days=LOOKBACK_DAYS)
        raw_rows = _fetch_raw(symbol)
        filings = sum(1 for raw in raw_rows if _in_window(raw, oldest))
        rows = [normalize_transaction(raw) for raw in raw_rows]
        kept = [t for t in rows if t and date.fromisoformat(t["date"]) >= oldest]
        kept.sort(key=lambda t: t["date"], reverse=True)
        return {
            "symbol": symbol,
            "days": LOOKBACK_DAYS,
            "summary": summarize(kept, filings),
            "transactions": kept[:MAX_TRANSACTIONS],
        }

    return _cache.get_or_fetch(symbol, INSIDER_TTL_SECONDS, load)
