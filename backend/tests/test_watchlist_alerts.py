# ruff: noqa: F811  (pytest fixtures are imported by name, then used as test arguments)

# Tests for per-stock alert settings (percent threshold, one-time target price) and for
# news alerts. Firestore, Alpha Vantage and the news feed are all faked.

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.services import news_alerts, news_service
from app.services.alphavantage import DataUnavailableError
from tests.test_alerts_settings import (
    UID,
    FakeCollection,
    add_stock,
    db,  # noqa: F401  (fixture, used by name)
    main,  # noqa: F401  (fixture, used by name)
    run_alert_check,
    set_price,
)

USER = {"uid": UID}


def stock_doc(db, symbol="AAPL") -> dict:
    return db.sub[(UID, "watchlist")].store[symbol]


def saved_alerts(db) -> list[dict]:
    collection = db.sub.get((UID, "alerts"))
    return list(collection.store.values()) if collection else []


def patch_settings(main, symbol="AAPL", **fields):
    return main.update_watchlist_alerts(symbol, main.WatchlistAlertSettings(**fields), user=USER)


def set_prices(main, monkeypatch, prices: dict):
    """Fake one quote response for several symbols."""
    response = MagicMock()
    response.json.return_value = {
        "data": [{"symbol": s, "close": str(p)} for s, p in prices.items()]
    }
    fake_get = MagicMock(return_value=response)
    monkeypatch.setattr(main.httpx, "get", fake_get)
    return fake_get


# ---------------- what the watchlist returns ----------------


def test_watchlist_shows_the_default_alert_settings(main, db):
    add_stock(db, "AAPL")
    item = main.get_watchlist(user=USER)[0]
    assert item["thresholdPercent"] == main.ALERT_THRESHOLD_PERCENT
    assert item["thresholdIsCustom"] is False
    assert item["targetPrice"] is None
    assert item["targetTriggered"] is False


# ---------------- editing the percent threshold ----------------


def test_the_threshold_can_be_changed_and_is_saved(main, db):
    add_stock(db, "AAPL")
    result = patch_settings(main, thresholdPercent=3.5)
    assert result["thresholdPercent"] == 3.5
    assert result["thresholdIsCustom"] is True
    assert main.get_watchlist(user=USER)[0]["thresholdPercent"] == 3.5


def test_sending_null_puts_back_the_default_threshold(main, db):
    add_stock(db, "AAPL")
    patch_settings(main, thresholdPercent=3.5)
    result = patch_settings(main, thresholdPercent=None)
    assert result["thresholdPercent"] == main.ALERT_THRESHOLD_PERCENT
    assert result["thresholdIsCustom"] is False
    assert "thresholdPercent" not in stock_doc(db)


@pytest.mark.parametrize("bad", [0, -2, 0.05, 51, 1000])
def test_a_threshold_outside_the_allowed_range_is_rejected(main, bad):
    with pytest.raises(ValidationError):
        main.WatchlistAlertSettings(thresholdPercent=bad)


def test_unknown_setting_names_are_rejected(main):
    with pytest.raises(ValidationError):
        main.WatchlistAlertSettings(volumeAlert=True)


def test_changing_the_threshold_lets_todays_alerts_fire_again(main, db):
    add_stock(db, "AAPL")
    stock_doc(db)["upAlertSentToday"] = True
    stock_doc(db)["downAlertSentToday"] = True
    patch_settings(main, thresholdPercent=5)
    assert stock_doc(db)["upAlertSentToday"] is False
    assert stock_doc(db)["downAlertSentToday"] is False


def test_settings_for_a_stock_not_on_the_watchlist_give_404(main, db):
    add_stock(db, "AAPL")
    with pytest.raises(HTTPException) as err:
        patch_settings(main, symbol="TSLA", thresholdPercent=2)
    assert err.value.status_code == 404


def test_a_custom_threshold_is_used_by_the_alert_check(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    patch_settings(main, thresholdPercent=5)

    set_price(main, monkeypatch, "AAPL", 103.0)  # +3%: over the 1% default, under 5%
    assert run_alert_check(main) == []

    set_price(main, monkeypatch, "AAPL", 106.0)  # +6%
    alerts = run_alert_check(main)
    assert [a["direction"] for a in alerts] == ["up"]
    assert alerts[0]["type"] == "price"


def test_a_tighter_threshold_alerts_on_a_smaller_move(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    patch_settings(main, thresholdPercent=0.5)
    set_price(main, monkeypatch, "AAPL", 100.6)  # +0.6%: under the 1% default
    assert len(run_alert_check(main)) == 1


def test_thresholds_are_kept_per_stock(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    add_stock(db, "MSFT", 100.0)
    patch_settings(main, symbol="AAPL", thresholdPercent=10)
    set_prices(main, monkeypatch, {"AAPL": 105.0, "MSFT": 105.0})
    assert [a["symbol"] for a in run_alert_check(main)] == ["MSFT"]


# ---------------- one-time target price ----------------


def test_a_target_above_the_price_is_saved_as_above(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    result = patch_settings(main, targetPrice=120)
    assert result["targetPrice"] == 120
    assert result["targetDirection"] == "above"
    assert result["targetTriggered"] is False


def test_a_target_below_the_price_is_saved_as_below(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    assert patch_settings(main, targetPrice=80)["targetDirection"] == "below"


def test_a_target_equal_to_the_price_is_rejected(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    with pytest.raises(HTTPException) as err:
        patch_settings(main, targetPrice=100)
    assert err.value.status_code == 400


def test_a_target_uses_the_saved_price_when_quotes_are_down(main, db, monkeypatch):
    import httpx

    add_stock(db, "AAPL", 100.0)
    monkeypatch.setattr(main.httpx, "get", MagicMock(side_effect=httpx.ConnectError("down")))
    assert patch_settings(main, targetPrice=120)["targetDirection"] == "above"


def test_a_target_cannot_be_set_with_no_price_at_all(main, db, monkeypatch):
    import httpx

    add_stock(db, "AAPL", 100.0)
    stock_doc(db)["alertBasePrice"] = None
    monkeypatch.setattr(main.httpx, "get", MagicMock(side_effect=httpx.ConnectError("down")))
    with pytest.raises(HTTPException) as err:
        patch_settings(main, targetPrice=120)
    assert err.value.status_code == 503


@pytest.mark.parametrize("bad", [0, -5, 2_000_000])
def test_a_target_price_outside_the_allowed_range_is_rejected(main, bad):
    with pytest.raises(ValidationError):
        main.WatchlistAlertSettings(targetPrice=bad)


def test_sending_null_removes_the_target(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    patch_settings(main, targetPrice=120)
    result = patch_settings(main, targetPrice=None)
    assert result["targetPrice"] is None
    assert "targetPrice" not in stock_doc(db)
    assert "targetDirection" not in stock_doc(db)


def test_reaching_an_upper_target_makes_one_alert(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    patch_settings(main, targetPrice=100.5)  # under the 1% threshold, so only the target fires

    set_price(main, monkeypatch, "AAPL", 100.4)  # not there yet
    assert run_alert_check(main) == []

    set_price(main, monkeypatch, "AAPL", 100.6)
    alerts = run_alert_check(main)
    assert [a["type"] for a in alerts] == ["target"]
    assert alerts[0]["direction"] == "up"
    assert "$100.50 target" in alerts[0]["message"]
    assert stock_doc(db)["targetTriggered"] is True


def test_reaching_a_lower_target_makes_a_down_alert(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    patch_settings(main, targetPrice=99.5)
    set_price(main, monkeypatch, "AAPL", 99.4)
    alerts = run_alert_check(main)
    assert [(a["type"], a["direction"]) for a in alerts] == [("target", "down")]


def test_a_target_only_fires_once(main, db, monkeypatch):
    """Target prices are one-time: staying past the target makes no second alert."""
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    patch_settings(main, targetPrice=100.5)

    set_price(main, monkeypatch, "AAPL", 100.6)
    run_alert_check(main)
    run_alert_check(main)
    set_price(main, monkeypatch, "AAPL", 100.4)  # drops back under the target
    set_price(main, monkeypatch, "AAPL", 100.7)  # and crosses it again
    run_alert_check(main)

    assert [a["type"] for a in saved_alerts(db)] == ["target"]


def test_setting_the_target_again_re_arms_it(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    patch_settings(main, targetPrice=100.5)
    set_price(main, monkeypatch, "AAPL", 100.6)
    run_alert_check(main)
    assert stock_doc(db)["targetTriggered"] is True

    # Re-arm at a new target above where the price is now
    result = patch_settings(main, targetPrice=100.8)
    assert result["targetTriggered"] is False
    assert result["targetDirection"] == "above"

    set_price(main, monkeypatch, "AAPL", 100.9)
    run_alert_check(main)
    assert [a["type"] for a in saved_alerts(db)] == ["target", "target"]


def test_a_target_and_a_percent_move_can_both_alert(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    patch_settings(main, targetPrice=105)
    set_price(main, monkeypatch, "AAPL", 110.0)
    types = sorted(a["type"] for a in run_alert_check(main))
    assert types == ["price", "target"]


def test_no_target_alert_when_price_alerts_are_off(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.0)
    patch_settings(main, targetPrice=105)
    db.users[UID] = {"notificationSettings": {"stockAlerts": False}}
    fake_get = set_price(main, monkeypatch, "AAPL", 110.0)
    assert run_alert_check(main) == []
    fake_get.assert_not_called()
    assert stock_doc(db)["targetTriggered"] is False  # still armed for when they turn it on


# ---------------- news alerts ----------------

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)


def article(title, published, url=None):
    return {
        "id": url or f"https://news.example/{title}",
        "title": title,
        "url": url or f"https://news.example/{title.replace(' ', '-')}",
        "publishedAt": published.isoformat(),
        "source": "Example",
    }


def watch_with_news(db, symbol="AAPL", seen=None, checked=None):
    add_stock(db, symbol, 100.0)
    stock_doc(db, symbol)["newsSeenAt"] = (seen or NOW - timedelta(hours=2)).isoformat()
    if checked:
        stock_doc(db, symbol)["newsCheckedAt"] = checked.isoformat()


def fake_news(monkeypatch, by_symbol):
    """Replace the news feed. `by_symbol` maps a symbol to a list of articles (or an Exception)."""
    calls = []

    def get_news(symbol, limit=10):
        calls.append(symbol)
        result = by_symbol.get(symbol, [])
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(news_service, "get_news", get_news)
    return calls


def test_a_new_article_makes_a_news_alert(main, db, monkeypatch):
    watch_with_news(db)
    fake_news(monkeypatch, {"AAPL": [article("Apple unveils chip", datetime.now(UTC))]})
    # price is flat, so only news can alert
    set_price(main, monkeypatch, "AAPL", 100.0)

    alerts = run_alert_check(main)

    assert [a["type"] for a in alerts] == ["news"]
    assert alerts[0]["symbol"] == "AAPL"
    assert alerts[0]["message"] == "AAPL news: Apple unveils chip"
    assert alerts[0]["direction"] is None
    assert alerts[0]["url"].startswith("https://news.example/")


def test_an_article_older_than_the_last_one_seen_makes_no_alert(main, db, monkeypatch):
    watch_with_news(db, seen=datetime.now(UTC) - timedelta(minutes=5))
    fake_news(
        monkeypatch,
        {"AAPL": [article("Old story", datetime.now(UTC) - timedelta(hours=3))]},
    )
    set_price(main, monkeypatch, "AAPL", 100.0)
    assert run_alert_check(main) == []


def test_the_same_article_never_alerts_twice(main, db, monkeypatch):
    watch_with_news(db)
    fake_news(monkeypatch, {"AAPL": [article("Apple unveils chip", datetime.now(UTC))]})
    set_price(main, monkeypatch, "AAPL", 100.0)
    run_alert_check(main)

    # Even once the check interval has passed, the article is already seen
    stock_doc(db)["newsCheckedAt"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    run_alert_check(main)

    assert [a["type"] for a in saved_alerts(db)] == ["news"]


def test_several_new_articles_make_one_alert(main, db, monkeypatch):
    watch_with_news(db)
    now = datetime.now(UTC)
    fake_news(
        monkeypatch,
        {
            "AAPL": [
                article("Third", now),
                article("Second", now - timedelta(minutes=10)),
                article("First", now - timedelta(minutes=20)),
            ]
        },
    )
    set_price(main, monkeypatch, "AAPL", 100.0)
    alerts = run_alert_check(main)
    assert len(alerts) == 1
    assert alerts[0]["message"] == "AAPL: 3 new articles. Latest: Third"


def test_a_long_headline_is_shortened(main, db, monkeypatch):
    watch_with_news(db)
    fake_news(monkeypatch, {"AAPL": [article("Word " * 60, datetime.now(UTC))]})
    set_price(main, monkeypatch, "AAPL", 100.0)
    message = run_alert_check(main)[0]["message"]
    assert message.endswith("…")
    assert len(message) < 140


def test_no_news_alert_when_news_alerts_are_off(main, db, monkeypatch):
    watch_with_news(db)
    db.users[UID] = {"notificationSettings": {"newsAlerts": False}}
    calls = fake_news(monkeypatch, {"AAPL": [article("Big news", datetime.now(UTC))]})
    set_price(main, monkeypatch, "AAPL", 100.0)

    assert run_alert_check(main) == []
    assert calls == []  # the news feed is not even asked


def test_turning_news_alerts_back_on_makes_alerts_again(main, db, monkeypatch):
    watch_with_news(db)
    db.users[UID] = {"notificationSettings": {"newsAlerts": False}}
    fake_news(monkeypatch, {"AAPL": [article("Big news", datetime.now(UTC))]})
    set_price(main, monkeypatch, "AAPL", 100.0)
    assert run_alert_check(main) == []

    db.users[UID] = {"notificationSettings": {"newsAlerts": True}}
    assert [a["type"] for a in run_alert_check(main)] == ["news"]


def test_price_alerts_off_still_allows_news_alerts(main, db, monkeypatch):
    watch_with_news(db)
    db.users[UID] = {"notificationSettings": {"stockAlerts": False}}
    fake_news(monkeypatch, {"AAPL": [article("Big news", datetime.now(UTC))]})
    fake_get = set_price(main, monkeypatch, "AAPL", 150.0)  # a huge move, ignored

    alerts = run_alert_check(main)

    assert [a["type"] for a in alerts] == ["news"]
    fake_get.assert_not_called()


def test_news_alerts_off_still_allows_price_alerts(main, db, monkeypatch):
    watch_with_news(db)
    db.users[UID] = {"notificationSettings": {"newsAlerts": False}}
    fake_news(monkeypatch, {"AAPL": [article("Big news", datetime.now(UTC))]})
    set_price(main, monkeypatch, "AAPL", 110.0)
    assert [a["type"] for a in run_alert_check(main)] == ["price"]


def test_a_stock_with_no_news_baseline_gets_one_and_no_alert(main, db, monkeypatch):
    """Stocks saved before news alerts existed must not alert on old headlines."""
    add_stock(db, "AAPL", 100.0)  # no newsSeenAt
    calls = fake_news(monkeypatch, {"AAPL": [article("Ancient", NOW - timedelta(days=30))]})
    set_price(main, monkeypatch, "AAPL", 100.0)

    assert run_alert_check(main) == []
    assert calls == []
    assert "newsSeenAt" in stock_doc(db)


def test_a_stock_is_not_rechecked_within_the_interval(main, db, monkeypatch):
    watch_with_news(db, checked=datetime.now(UTC) - timedelta(minutes=2))
    calls = fake_news(monkeypatch, {"AAPL": [article("News", datetime.now(UTC))]})
    set_price(main, monkeypatch, "AAPL", 100.0)
    assert run_alert_check(main) == []
    assert calls == []


def test_a_news_feed_failure_does_not_break_alerts(main, db, monkeypatch):
    watch_with_news(db)
    fake_news(monkeypatch, {"AAPL": DataUnavailableError("down")})
    set_price(main, monkeypatch, "AAPL", 110.0)

    alerts = run_alert_check(main)

    assert [a["type"] for a in alerts] == ["price"]  # price alerts still work
    assert "newsCheckedAt" in stock_doc(db)  # and the failing feed is not hammered


def test_an_unexpected_news_error_does_not_break_alerts(main, db, monkeypatch):
    watch_with_news(db)
    fake_news(monkeypatch, {"AAPL": RuntimeError("boom")})
    set_price(main, monkeypatch, "AAPL", 110.0)
    assert [a["type"] for a in run_alert_check(main)] == ["price"]


def test_only_a_few_stocks_are_checked_per_poll(main, db, monkeypatch):
    symbols = [f"S{i}" for i in range(8)]
    for symbol in symbols:
        watch_with_news(db, symbol)
    calls = fake_news(monkeypatch, {})
    set_prices(main, monkeypatch, {s: 100.0 for s in symbols})

    run_alert_check(main)
    assert len(calls) == news_alerts.MAX_STOCKS_PER_CHECK

    # The next poll picks up the stocks that were skipped
    run_alert_check(main)
    assert set(calls) == set(symbols)


def test_adding_a_stock_starts_news_from_now(main, db, monkeypatch):
    """A stock added through the API gets a news baseline of 'now', not a flood of old news."""
    from unittest.mock import MagicMock

    response = MagicMock()
    response.json.return_value = {"bestMatches": [], "data": [{"symbol": "AAPL", "close": "100"}]}
    monkeypatch.setattr(main.httpx, "get", MagicMock(return_value=response))
    db.users.setdefault(UID, {})
    db.sub.setdefault((UID, "watchlist"), FakeCollection({}))

    before = datetime.now(UTC)
    main.add_to_watchlist(main.WatchlistRequest(symbol="aapl"), user=USER)

    seen = datetime.fromisoformat(stock_doc(db)["newsSeenAt"])
    assert seen >= before


def test_the_alert_list_says_what_kind_each_alert_is(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 110.0)
    alerts = run_alert_check(main)
    assert alerts[0]["type"] == "price"
    assert "url" in alerts[0]
