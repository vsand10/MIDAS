# Tests for the after-hours fix: bulk quotes with an empty "close" are filled in from GLOBAL_QUOTE

import json

from app.services import alphavantage as av
from app.services import market_service

EMPTY_ROW = {"symbol": "AAPL", "close": "", "previous_close": "349.46", "change": "", "change_percent": ""}
GOOD_ROW = {"symbol": "MSFT", "close": "420.00", "previous_close": "410.00", "change": "10.00", "change_percent": "2.4390"}


def fake_av(monkeypatch, bulk, global_quotes):
    """Fakes the network. global_quotes maps a symbol to its GLOBAL_QUOTE reply (or None for an error)."""
    calls = []

    def send(params):
        calls.append(params)
        if params["function"] == "REALTIME_BULK_QUOTES":
            return 200, json.dumps({"message": "success", "data": bulk})
        reply = global_quotes.get(params["symbol"])
        if reply is None:
            return 200, json.dumps({"Error Message": "Invalid API call."})
        return 200, json.dumps({"Global Quote": reply})

    monkeypatch.setattr(av, "_send", send)
    return calls


AAPL_GLOBAL = {
    "01. symbol": "AAPL",
    "05. price": "349.4600",
    "08. previous close": "345.8700",
    "09. change": "3.5900",
    "10. change percent": "1.0380%",
}


def test_empty_close_is_filled_from_the_last_session(monkeypatch):
    fake_av(monkeypatch, [EMPTY_ROW], {"AAPL": AAPL_GLOBAL})
    row = market_service._fetch_quotes(["AAPL"])[0]
    assert row["close"] == "349.4600"
    assert row["previous_close"] == "345.8700"
    assert av.to_float(row["change"]) == 3.59
    assert av.to_float(row["change_percent"]) == 1.038  # "1.0380%" is read without the % sign


def test_rows_with_a_price_cost_no_extra_calls(monkeypatch):
    calls = fake_av(monkeypatch, [GOOD_ROW], {})
    assert market_service._fetch_quotes(["MSFT"]) == [GOOD_ROW]
    assert [c["function"] for c in calls] == ["REALTIME_BULK_QUOTES"]


def test_only_the_empty_rows_are_filled_and_order_is_kept(monkeypatch):
    calls = fake_av(monkeypatch, [GOOD_ROW, EMPTY_ROW], {"AAPL": AAPL_GLOBAL})
    rows = market_service._fetch_quotes(["MSFT", "AAPL"])
    assert [r["symbol"] for r in rows] == ["MSFT", "AAPL"]
    assert rows[0] == GOOD_ROW
    assert [c["symbol"] for c in calls if c["function"] == "GLOBAL_QUOTE"] == ["AAPL"]


def test_a_stock_global_quote_cannot_find_stays_as_it_was(monkeypatch):
    fake_av(monkeypatch, [EMPTY_ROW], {})
    assert market_service._fetch_quotes(["AAPL"]) == [EMPTY_ROW]


def test_last_session_quotes_are_cached(monkeypatch):
    calls = fake_av(monkeypatch, [EMPTY_ROW], {"AAPL": AAPL_GLOBAL})
    market_service._fetch_quotes(["AAPL"])
    market_service._fetch_quotes(["AAPL"])
    assert [c["function"] for c in calls].count("GLOBAL_QUOTE") == 1


def test_the_entitlement_setting_is_sent(monkeypatch):
    monkeypatch.setenv("ALPHA_VANTAGE_ENTITLEMENT", "realtime")
    calls = fake_av(monkeypatch, [EMPTY_ROW], {"AAPL": AAPL_GLOBAL})
    market_service._fetch_quotes(["AAPL"])
    assert calls[-1]["entitlement"] == "realtime"


def test_at_most_forty_extra_calls(monkeypatch):
    rows = [{**EMPTY_ROW, "symbol": f"S{i}"} for i in range(60)]
    calls = fake_av(monkeypatch, rows, {f"S{i}": AAPL_GLOBAL for i in range(60)})
    market_service._fetch_quotes([r["symbol"] for r in rows])
    assert [c["function"] for c in calls].count("GLOBAL_QUOTE") == av.MAX_FILLED_QUOTES


def test_junk_rows_are_ignored():
    assert av.fill_missing_quotes([None, "x", {"close": ""}]) == [None, "x", {"close": ""}]
