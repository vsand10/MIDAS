# Main FastAPI file for starting the MIDAS backend and connecting API routes
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from google.cloud import firestore
from pydantic import BaseModel

from app.deps import get_current_user, init_firebase
from app.routers import account, chat, market, news, trending, why
from app.routers.sentiment_analysis import router as sentiment_router
from app.services.alphavantage import entitlement, quote_price, to_float
from app.services.notification_settings import should_notify
from app.stock_detail import router as stock_detail_router

load_dotenv()
init_firebase()

# Firestore connection for watchlist data
db = firestore.Client(
    project=os.getenv("FIREBASE_PROJECT_ID")
)

# Create the main FastAPI application for MIDAS
app = FastAPI(title="MIDAS API")

# Home market data and stock news routes (see app/routers)
app.include_router(market.router)
app.include_router(news.router)
app.include_router(chat.router)
app.include_router(why.router)
app.include_router(account.router)
app.include_router(trending.router)


# Default route that shows a message when MIDAS API is opened
@app.get("/")
def home():
    return {"message": "MIDAS API is running"}

# Health check route to test if backend can respond
@app.get("/health")
@app.get("/api/health")
def health():
    return {"status": "ok"}

# GET /api/me (account info) and /api/me/notification-settings live in app/routers/account.py


# Search for stocks using Alpha Vantage
@app.get("/api/stocks/search")
async def search_stocks(q: str, sector: str = "All"):

    # Remove extra spaces from the user's search text
    query = q.strip()

    # Return an empty list if the search is blank
    if not query:
        return []

    # Get the Alpha Vantage API key from the .env file
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")

    # Show an error if the API key is missing
    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Alpha Vantage API key is not configured",
        )

    # Parameters for Alpha Vantage Symbol Search
    search_params = {
        "function": "SYMBOL_SEARCH",
        "keywords": query,
        "apikey": api_key,
    }

    try:
        # Connect to Alpha Vantage
        async with httpx.AsyncClient(timeout=10.0) as client:

            # Search for stocks by ticker or company name
            response = await client.get(
                "https://www.alphavantage.co/query",
                params=search_params,
            )

            # Raise an error if Alpha Vantage does not respond successfully
            response.raise_for_status()

            # Convert the API response from JSON into Python data
            data = response.json()

            # Get matching stocks
            matches = data.get("bestMatches", [])

            # Store the final search results
            results = []

            # Check the first 8 search results
            for stock in matches[:8]:

                symbol = stock.get("1. symbol")
                name = stock.get("2. name")
                region = stock.get("4. region", "")

                # Skip results that are not U.S. listings
                if region != "United States":
                    continue
                # Skip a result if it does not have a stock symbol
                if not symbol:
                    continue

                stock_sector = ""

                # Only check company sector when the user selects
                # Tech, Energy, Finance, or Health
                if sector != "All":

                    # Parameters for Alpha Vantage Company Overview
                    overview_params = {
                        "function": "OVERVIEW",
                        "symbol": symbol,
                        "apikey": api_key,
                    }

                    # Get company information
                    overview_response = await client.get(
                        "https://www.alphavantage.co/query",
                        params=overview_params,
                    )

                    overview_response.raise_for_status()

                    # Convert company information from JSON
                    overview = overview_response.json()

                    # Get the company's sector
                    stock_sector = overview.get("Sector", "")

                    # Match Alpha Vantage sector names
                    # with the sector buttons used by MIDAS
                    sector_map = {
                        "Tech": [
                            "TECHNOLOGY",
                        ],
                        "Energy": [
                            "ENERGY",
                            "ENERGY & TRANSPORTATION",
                        ],
                        "Finance": [
                            "FINANCE",
                            "FINANCIAL SERVICES",
                        ],
                        "Health": [
                            "HEALTHCARE",
                            "HEALTH CARE",
                            "LIFE SCIENCES",
                        ],
                    }

                    # Get the Alpha Vantage sectors allowed
                    # for the selected MIDAS sector
                    allowed_sectors = sector_map.get(sector, [])

                    # Skip the stock if it does not match
                    # the selected sector
                    if stock_sector.upper() not in allowed_sectors:
                        continue

                # Convert the Alpha Vantage result
                # into the format used by MIDAS
                results.append(
                    {
                        "symbol": symbol,
                        "name": name,
                        "sector": stock_sector,
                        "price": None,
                        "change": None,
                        "changePercent": None,
                    }
                )

            # Return the matching stocks to the React frontend
            return results

    # Show an error if Alpha Vantage cannot be reached
    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Could not connect to Alpha Vantage",
        )



# Get realtime quotes for multiple stocks using Alpha Vantage
@app.get("/api/stocks/quotes")
async def get_stock_quotes(symbols: str):
    # Get the Alpha Vantage API key from the .env file
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Alpha Vantage API key is not configured",
        )

    # Remove extra spaces and empty symbols
    symbol_list = [
        symbol.strip().upper()
        for symbol in symbols.split(",")
        if symbol.strip()
    ]

    if not symbol_list:
        return []

    params = {
        "function": "REALTIME_BULK_QUOTES",
        "symbol": ",".join(symbol_list),
        "apikey": api_key,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                "https://www.alphavantage.co/query",
                params=params,
            )

        response.raise_for_status()
        data = response.json()

        quotes = data.get("data", [])

        rows = []
        for quote in quotes:
            price = quote_price(quote)
            # No usable price: leave the stock out (the app hides it) instead of showing $0.00
            if price is None:
                continue
            rows.append(
                {
                    "symbol": quote.get("symbol"),
                    "price": price,
                    "change": to_float(quote.get("change")) or 0.0,
                    "changePercent": to_float(quote.get("change_percent")) or 0.0,
                }
            )
        return rows

    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Could not get stock quotes from Alpha Vantage",
        )    

# ---------------- Watchlist ----------------
# Watchlist
@app.get("/api/watchlist")
def get_watchlist(user: dict = Depends(get_current_user)):
    uid = user["uid"]

    watchlist_ref = (
        db.collection("users")
        .document(uid)
        .collection("watchlist")
    )

    docs = watchlist_ref.stream()

    return [
    {
        "symbol": doc.id,
        "name": doc.to_dict().get("name", doc.id),
        "sector": doc.to_dict().get("sector", ""),
    }
    for doc in docs
]

class WatchlistRequest(BaseModel):
    symbol: str

# Add a stock to the current user's watchlist
@app.post("/api/watchlist")
def add_to_watchlist(
    request: WatchlistRequest,
    user: dict = Depends(get_current_user),
):
    uid = user["uid"]
    symbol = request.symbol.strip().upper()

    if not symbol:
        raise HTTPException(status_code=400, detail="Stock symbol is required")

    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")

    # Find the company name
    name = symbol

    try:
        response = httpx.get(
            "https://www.alphavantage.co/query",
            params={
                "function": "SYMBOL_SEARCH",
                "keywords": symbol,
                "apikey": api_key,
            },
            timeout=10.0,
        )

        data = response.json()

        for match in data.get("bestMatches", []):
            if match.get("1. symbol", "").upper() == symbol:
                name = match.get("2. name", symbol)
                break

    except httpx.HTTPError:
        pass

    # Find the company's sector
    sector = ""

    try:
        response = httpx.get(
            "https://www.alphavantage.co/query",
            params={
                "function": "OVERVIEW",
                "symbol": symbol,
                "apikey": api_key,
            },
            timeout=10.0,
        )

        overview = response.json()
        sector = overview.get("Sector", "")

    except httpx.HTTPError:
        pass

    # Save the stock price when it is first added to the watchlist.
    # This becomes the reference price for the stock alert (see ALERT_THRESHOLD_PERCENT).
    alert_base_price = None

    try:
        response = httpx.get(
            "https://www.alphavantage.co/query",
            params={
                "function": "REALTIME_BULK_QUOTES",
                "symbol": symbol,
                "apikey": api_key,
            },
            timeout=10.0,
        )

        response.raise_for_status()
        data = response.json()

        quotes = data.get("data", [])

        if quotes:
            alert_base_price = quote_price(quotes[0])

    except httpx.HTTPError:
        pass

    user_ref = db.collection("users").document(uid)

    user_ref.set(
        {
            "email": user.get("email"),
        },
        merge=True,
    )

    watchlist_ref = user_ref.collection("watchlist").document(symbol)

    watchlist_ref.set(
    {
        "symbol": symbol,
        "name": name,
        "sector": sector,
        "addedAt": firestore.SERVER_TIMESTAMP,
        "alertBasePrice": alert_base_price,
        "alertBaseDate": datetime.now(
            ZoneInfo("America/New_York")
        ).date().isoformat(),
        "upAlertSentToday": False,
        "downAlertSentToday": False,
    }
)

    return {
        "symbol": symbol,
        "name": name,
        "sector": sector,
        "added": True,
    }


    
# Remove a stock from the current user's watchlist
@app.delete("/api/watchlist/{symbol}")
def remove_from_watchlist(
    symbol: str,
    user: dict = Depends(get_current_user),
):
    uid = user["uid"]
    symbol = symbol.upper()

    user_ref = db.collection("users").document(uid)

    # Remove the stock from the watchlist.
    watchlist_ref = user_ref.collection("watchlist").document(symbol)
    watchlist_ref.delete()

    # Remove old alerts for this stock.
    alerts_ref = (
        user_ref
        .collection("alerts")
        .where("symbol", "==", symbol)
    )

    for alert_doc in alerts_ref.stream():
        alert_doc.reference.delete()

    return {
        "symbol": symbol,
        "removed": True,
    }


# ---------------- Stock Alerts ----------------

# How far a stock must move (in percent) from its reference price before an alert is made.
# One value for every user for now. A later story will let each user set their own, so
# anything that needs the threshold should read it from here, not repeat the number.
ALERT_THRESHOLD_PERCENT = 1.0


def get_daily_open(symbol: str, api_key: str) -> tuple[str, float] | None:
    """Return the newest trading date and its opening price."""

    try:
        response = httpx.get(
            "https://www.alphavantage.co/query",
            params={
                "function": "TIME_SERIES_DAILY",
                "symbol": symbol,
                "apikey": api_key,
                **entitlement(),
            },
            timeout=10.0,
        )

        response.raise_for_status()
        data = response.json()

    except httpx.HTTPError:
        return None

    daily = data.get("Time Series (Daily)", {})

    if not daily:
        return None

    latest_date = max(daily.keys())
    latest_bar = daily.get(latest_date, {})

    try:
        opening_price = float(latest_bar.get("1. open"))
    except (TypeError, ValueError):
        return None

    return latest_date, opening_price


@app.get("/api/alerts")
def get_alerts(
    limit: int = 10,
    user: dict = Depends(get_current_user),
):
    uid = user["uid"]

    user_ref = db.collection("users").document(uid)

    # Respect Profile > Notification Settings: with stock alerts turned off, nothing is
    # checked and no new alert is made. (Alerts already saved are still listed below.)
    stock_alerts_on = should_notify(uid, "stockAlerts", db)

    watchlist_ref = user_ref.collection("watchlist")
    watchlist_docs = list(watchlist_ref.stream())

    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="Alpha Vantage API key is not configured",
        )

    # Current U.S. market date.
    today_market_date = datetime.now(
        ZoneInfo("America/New_York")
    ).date().isoformat()

    if watchlist_docs and stock_alerts_on:
        symbols = [doc.id for doc in watchlist_docs]

        try:
            response = httpx.get(
                "https://www.alphavantage.co/query",
                params={
                    "function": "REALTIME_BULK_QUOTES",
                    "symbol": ",".join(symbols),
                    "apikey": api_key,
                },
                timeout=10.0,
            )

            response.raise_for_status()
            data = response.json()

        except httpx.HTTPError:
            raise HTTPException(
                status_code=502,
                detail="Could not check stock alerts",
            ) from None

        quotes = data.get("data", [])

        quote_map = {
            str(quote.get("symbol", "")).upper(): quote
            for quote in quotes
        }

        for doc in watchlist_docs:
            stock = doc.to_dict()

            symbol = doc.id

            quote = quote_map.get(symbol)

            if not quote:
                continue

            current_price = quote_price(quote)

            if current_price is None:
                continue

            base_price = stock.get("alertBasePrice")
            base_date = stock.get("alertBaseDate")

            # If the stock was added today, keep using the
            # price from when the user added it to the watchlist.
            if base_date == today_market_date:
                up_alert_sent = stock.get(
                    "upAlertSentToday",
                    False,
                )

                down_alert_sent = stock.get(
                    "downAlertSentToday",
                    False,
                )

            else:
                # The stock was added on an earlier day.
                # Use today's market opening price as the new reference.
                daily_open = get_daily_open(symbol, api_key)

                print(
                    "DAILY OPEN DEBUG:",
                    symbol,
                    daily_open,
                    today_market_date,
                )

                if daily_open is None:
                    continue

                trading_date, opening_price = daily_open

                # Only switch to the opening price if Alpha Vantage
                # has data for today's trading date.
                if trading_date != today_market_date:
                    continue

                base_price = opening_price
                base_date = trading_date

                doc.reference.update(
                    {
                        "alertBasePrice": base_price,
                        "alertBaseDate": base_date,
                        "upAlertSentToday": False,
                        "downAlertSentToday": False,
                    }
                )

                up_alert_sent = False
                down_alert_sent = False

            if base_price is None or base_price <= 0:
                continue

            percent_change = (
                (current_price - base_price)
                / base_price
            ) * 100

            # Send at most one UP alert for this stock today.
            if (
                percent_change >= ALERT_THRESHOLD_PERCENT
                and not up_alert_sent
            ):
                message = (
                    f"{symbol} moved up {percent_change:.1f}% "
                    f"and crossed ${current_price:.2f}"
                )

                alert_id = f"{base_date}_{symbol}_up"

                user_ref.collection("alerts").document(alert_id).set(
                    {
                        "symbol": symbol,
                        "message": message,
                        "direction": "up",
                        "time": firestore.SERVER_TIMESTAMP,
                        "referencePrice": base_price,
                        "currentPrice": current_price,
                        "referenceDate": base_date,
                    }
                )

                doc.reference.update(
                    {
                        "upAlertSentToday": True,
                    }
                )

            # Send at most one DOWN alert for this stock today.
            elif (
                percent_change <= -ALERT_THRESHOLD_PERCENT
                and not down_alert_sent
            ):

                message = (
                    f"{symbol} moved down {abs(percent_change):.1f}% "
                    f"and dropped below ${current_price:.2f}"
                )

                alert_id = f"{base_date}_{symbol}_down"

                user_ref.collection("alerts").document(alert_id).set(
                    {
                        "symbol": symbol,
                        "message": message,
                        "direction": "down",
                        "time": firestore.SERVER_TIMESTAMP,
                        "referencePrice": base_price,
                        "currentPrice": current_price,
                        "referenceDate": base_date,
                    }
                )

                doc.reference.update(
                    {
                        "downAlertSentToday": True,
                    }
                )

    # Return recent saved alerts.
    alerts_ref = (
        user_ref
        .collection("alerts")
        .order_by(
            "time",
            direction=firestore.Query.DESCENDING,
        )
        .limit(min(limit, 50))
    )

    results = []

    for alert_doc in alerts_ref.stream():
        alert = alert_doc.to_dict()

        alert_time = alert.get("time")

        results.append(
            {
                "id": alert_doc.id,
                "symbol": alert.get("symbol"),
                "message": alert.get("message"),
                "direction": alert.get("direction"),
                "time": (
                    alert_time.isoformat()
                    if alert_time
                    else None
                ),
                "reason": alert.get("reason"),
            }
        )

    return results





# Included last on purpose: its "/api/stocks/{symbol}" route would otherwise swallow the
# fixed paths "/api/stocks/search" and "/api/stocks/quotes" defined above.
app.include_router(stock_detail_router)
app.include_router(sentiment_router)
