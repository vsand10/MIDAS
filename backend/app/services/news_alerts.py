# News alerts: makes an in-app alert when new news comes out about a watchlist stock.
#
# Like the price alerts, this runs from GET /api/alerts (the app polls it every minute),
# so alerts are made while the app is open. It reads the same news feed as the News
# screen (news_service.get_news), so an alert always matches an article the user can open.
#
# Saved on each watchlist stock (users/{uid}/watchlist/{symbol}):
#   newsSeenAt     ISO time of the newest article already alerted on. Only articles
#                  published after this make an alert. Set when the stock is added, so
#                  adding a stock never floods the user with old headlines.
#   newsCheckedAt  ISO time of the last check, so each stock is checked at most every
#                  NEWS_CHECK_INTERVAL (news_service caches for 10 minutes anyway).

import logging
from datetime import UTC, datetime, timedelta

from google.cloud import firestore

from app.services import news_service
from app.services.alphavantage import DataUnavailableError

log = logging.getLogger(__name__)

NEWS_CHECK_INTERVAL = timedelta(minutes=10)
# Each stock's news is one Alpha Vantage request. Checking only a few per poll keeps a
# long watchlist from using up the request limit; the rest are checked on the next polls.
MAX_STOCKS_PER_CHECK = 5
ARTICLES_PER_CHECK = 10
HEADLINE_CHARS = 110


def _parse(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _shorten(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= HEADLINE_CHARS else text[: HEADLINE_CHARS - 1].rstrip() + "…"


def build_message(symbol: str, articles: list[dict]) -> str:
    """One line for the alert: the newest headline, plus how many more there are."""
    headline = _shorten(articles[0]["title"])
    if len(articles) == 1:
        return f"{symbol} news: {headline}"
    return f"{symbol}: {len(articles)} new articles. Latest: {headline}"


def check_news_alerts(user_ref, watchlist_docs, now: datetime | None = None) -> int:
    """Make a news alert for each watchlist stock with articles newer than the last one
    seen. Returns how many alerts were made. Call only when the user has news alerts on."""
    now = now or datetime.now(UTC)
    now_iso = now.isoformat()
    due = []

    for doc in watchlist_docs:
        stock = doc.to_dict() or {}
        if _parse(stock.get("newsSeenAt")) is None:
            # A stock saved before news alerts existed: start from now, alert on nothing old
            doc.reference.update({"newsSeenAt": now_iso, "newsCheckedAt": now_iso})
            continue
        checked = _parse(stock.get("newsCheckedAt"))
        if checked is None or now - checked >= NEWS_CHECK_INTERVAL:
            due.append((checked or datetime.min.replace(tzinfo=UTC), doc, stock))

    # Longest-waiting stocks first, so every stock gets its turn
    due.sort(key=lambda item: item[0])
    made = 0

    for _, doc, stock in due[:MAX_STOCKS_PER_CHECK]:
        symbol = doc.id
        seen_at = _parse(stock.get("newsSeenAt"))
        # Mark as checked even if the news is unavailable, so a failing feed is not
        # retried on every poll.
        updates = {"newsCheckedAt": now_iso}
        try:
            articles = news_service.get_news(symbol, ARTICLES_PER_CHECK)
        except DataUnavailableError:
            log.warning("News unavailable while checking alerts for %s", symbol)
            doc.reference.update(updates)
            continue

        fresh = [
            a for a in articles if (published := _parse(a.get("publishedAt"))) and published > seen_at
        ]
        if fresh:
            fresh.sort(key=lambda a: a["publishedAt"], reverse=True)  # newest first
            newest = fresh[0]
            newest_time = _parse(newest["publishedAt"])
            alert_id = f"news_{symbol}_{newest_time.strftime('%Y%m%dT%H%M%S')}"
            user_ref.collection("alerts").document(alert_id).set(
                {
                    "symbol": symbol,
                    "type": "news",
                    "message": build_message(symbol, fresh),
                    "direction": None,
                    "url": newest.get("url"),
                    "time": firestore.SERVER_TIMESTAMP,
                }
            )
            updates["newsSeenAt"] = newest_time.isoformat()
            made += 1

        doc.reference.update(updates)

    return made
