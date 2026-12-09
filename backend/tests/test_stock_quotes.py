# ruff: noqa: F811  (pytest fixtures are imported by name, then used as test arguments)

# /api/stocks/quotes feeds Search results, Recent Searches and the Watchlist. It must give
# the same numbers as the Trending list, which uses the same quote source.

import pytest
from fastapi import HTTPException

from app.services import trending_service
from app.services.alphavantage import DataUnavailableError
from tests.test_alerts_settings import main  # noqa: F401  (fixture, used by name)


@pytest.fixture(autouse=True)
def fresh_quote_cache():
    trending_service._quote_cache.clear()
    trending_service._bulk_disabled_until = 0.0
    yield
    trending_service._quote_cache.clear()


MSFT = {"price": 421.55, "change": -3.2, "changePercent": -0.75, "day": "2026-12-08"}


def fake_fetch(monkeypatch, quotes: dict):
    """Replace the one-stock Alpha Vantage call. A missing symbol means 'no quote'."""
    calls = []

    def fetch_one(symbol):
        calls.append(symbol)
        return quotes.get(symbol)

    monkeypatch.setattr(trending_service, "_fetch_one", fetch_one)
    return calls


def test_quotes_have_price_change_and_percent(main, monkeypatch):
    fake_fetch(monkeypatch, {"MSFT": MSFT})
    assert main.get_stock_quotes("MSFT") == [
        {"symbol": "MSFT", "price": 421.55, "change": -3.2, "changePercent": -0.75}
    ]


def test_search_and_trending_show_the_same_numbers(main, monkeypatch):
    """The reported bug: MSFT was right in Trending but not in Search / Recent Searches."""
    fake_fetch(monkeypatch, {"MSFT": MSFT})
    in_search = main.get_stock_quotes("msft")[0]
    in_trending = next(
        s for s in trending_service.get_trending("Tech", 10)["stocks"] if s["symbol"] == "MSFT"
    )
    for field in ("price", "change", "changePercent"):
        assert in_search[field] == in_trending[field]


def test_a_missing_change_is_worked_out_not_shown_as_zero(main, monkeypatch):
    """Before: no change fields meant a silent 0.00 / 0.00%. Now it comes from the previous close."""
    reply = {
        "Global Quote": {
            "05. price": "420.00",
            "08. previous close": "400.00",
            "07. latest trading day": "2026-12-08",
        }
    }
    monkeypatch.setattr(trending_service, "av_get", lambda function, **params: reply)
    row = main.get_stock_quotes("MSFT")[0]
    assert row["change"] == 20.0
    assert row["changePercent"] == 5.0


def test_a_stock_with_no_quote_is_left_out_not_shown_as_zero(main, monkeypatch):
    fake_fetch(monkeypatch, {"MSFT": MSFT})
    rows = main.get_stock_quotes("MSFT,ZZZZ")
    assert [r["symbol"] for r in rows] == ["MSFT"]


def test_symbols_are_cleaned_and_fetched_once(main, monkeypatch):
    calls = fake_fetch(monkeypatch, {"MSFT": MSFT})
    rows = main.get_stock_quotes(" msft , MSFT,, Msft ")
    assert len(rows) == 1
    assert calls == ["MSFT"]


def test_a_quote_is_reused_for_a_couple_of_minutes(main, monkeypatch):
    calls = fake_fetch(monkeypatch, {"MSFT": MSFT})
    main.get_stock_quotes("MSFT")
    main.get_stock_quotes("MSFT")
    assert calls == ["MSFT"]


def test_blank_symbols_give_an_empty_list(main, monkeypatch):
    calls = fake_fetch(monkeypatch, {})
    assert main.get_stock_quotes(" , ,") == []
    assert calls == []


def test_no_quotes_at_all_is_a_502_not_an_empty_list(main, monkeypatch):
    def down(function, **params):
        raise DataUnavailableError("rate limited")

    monkeypatch.setattr(trending_service, "av_get", down)
    with pytest.raises(HTTPException) as err:
        main.get_stock_quotes("MSFT")
    assert err.value.status_code == 502


def test_a_missing_api_key_is_a_500(main, monkeypatch):
    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY", raising=False)
    with pytest.raises(HTTPException) as err:
        main.get_stock_quotes("MSFT")
    assert err.value.status_code == 500
