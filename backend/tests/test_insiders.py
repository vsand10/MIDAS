# Tests for INSIDER-01: insider activity (no internet: Alpha Vantage is replaced with fake rows)

import json
from datetime import UTC, datetime, timedelta

from app.services import alphavantage as av
from app.services import insider_service


def days_ago(n):
    return (datetime.now(UTC).date() - timedelta(days=n)).isoformat()


def row(name="COOK TIMOTHY D", code="P", shares="1000", price="150.00", ago=5, title="CEO"):
    return {
        "transaction_date": days_ago(ago),
        "ticker": "AAPL",
        "executive": name,
        "executive_title": title,
        "security_type": "Common Stock",
        "acquisition_or_disposal": code,
        "shares": shares,
        "share_price": price,
    }


def fake_av(monkeypatch, rows):
    calls = []

    def send(params):
        calls.append(params)
        return 200, json.dumps({"symbol": params["symbol"], "data": rows})

    monkeypatch.setattr(av, "_send", send)
    return calls


# ---------------- One row ----------------


def test_a_purchase_row_is_cleaned_up():
    t = insider_service.normalize_transaction(row())
    assert t == {
        "name": "Cook Timothy D",
        "title": "CEO",
        "type": "buy",
        "date": days_ago(5),
        "shares": 1000,
        "price": 150.0,
        "value": 150000,
    }


def test_a_sale_row_is_a_sell():
    assert insider_service.normalize_transaction(row(code="S"))["type"] == "sell"


def test_codes_that_are_not_buys_or_sells_are_dropped():
    for code in ["A", "M", "F", "G", "I", "J", "D", "", None]:
        assert insider_service.normalize_transaction(row(code=code)) is None


def test_code_is_read_case_and_space_insensitively():
    assert insider_service.normalize_transaction(row(code=" p "))["type"] == "buy"


def test_unusable_rows_are_dropped():
    for bad in [None, "x", row(shares="0"), row(shares="None"), row(name=""), {**row(), "transaction_date": "soon"}]:
        assert insider_service.normalize_transaction(bad) is None


def test_missing_price_keeps_the_row_without_a_value():
    t = insider_service.normalize_transaction(row(price="None"))
    assert t["price"] is None and t["value"] is None


# ---------------- The summary ----------------


def tx(kind, name, value):
    return {"type": kind, "name": name, "value": value}


def test_no_rows_means_no_signal():
    s = insider_service.summarize([])
    assert s["signal"] == "none"
    assert s["headline"] == "No open-market insider buys or sells in the last 90 days"


def test_only_buys_is_buying():
    s = insider_service.summarize([tx("buy", "A", 100), tx("buy", "B", 50)])
    assert s["signal"] == "buying"
    assert s["buyInsiders"] == 2 and s["buyValue"] == 150
    assert s["headline"] == "2 insiders bought in the last 90 days"


def test_only_sells_is_selling():
    s = insider_service.summarize([tx("sell", "A", 100)])
    assert s["signal"] == "selling"
    assert s["headline"] == "1 sold in the last 90 days"


def test_value_decides_when_both_sides_trade():
    assert insider_service.summarize([tx("buy", "A", 300), tx("sell", "B", 100)])["signal"] == "buying"
    assert insider_service.summarize([tx("buy", "A", 100), tx("sell", "B", 300)])["signal"] == "selling"
    assert insider_service.summarize([tx("buy", "A", 150), tx("sell", "B", 100)])["signal"] == "mixed"


def test_one_insider_with_several_trades_counts_once():
    s = insider_service.summarize([tx("buy", "A", 10), tx("buy", "A", 10), tx("sell", "B", 1)])
    assert s["buyInsiders"] == 1 and s["buyTransactions"] == 2
    assert s["headline"] == "1 insider bought and 1 sold in the last 90 days"


def test_rows_without_a_price_still_count_but_add_no_value():
    s = insider_service.summarize([tx("buy", "A", None)])
    assert s["signal"] == "buying" and s["buyValue"] == 0


def test_empty_wording_depends_on_whether_any_filings_exist():
    none_at_all = insider_service.summarize([], filings=0)["headline"]
    only_other = insider_service.summarize([], filings=5)["headline"]
    assert none_at_all == "No insider filings found for this ticker in the last 90 days"
    assert only_other == "No open-market insider buys or sells in the last 90 days"


# ---------------- The whole thing ----------------


def test_get_insiders_filters_sorts_and_summarizes(monkeypatch):
    rows = [
        row(name="OLD GUY", ago=5),
        row(name="NEWER", code="S", ago=2),
        row(name="TOO OLD", ago=200),
        row(name="GRANT", code="A", ago=1),
    ]
    fake_av(monkeypatch, rows)
    result = insider_service.get_insiders("aapl")
    assert result["symbol"] == "AAPL" and result["days"] == 90
    assert [t["name"] for t in result["transactions"]] == ["Newer", "Old Guy"]
    assert result["summary"]["signal"] == "mixed"


def test_at_most_25_rows_are_returned(monkeypatch):
    fake_av(monkeypatch, [row(name=f"P{i}", ago=1) for i in range(40)])
    assert len(insider_service.get_insiders("AAPL")["transactions"]) == 25


def test_request_asks_for_recent_filings_and_is_cached(monkeypatch):
    calls = fake_av(monkeypatch, [row()])
    insider_service.get_insiders("AAPL")
    insider_service.get_insiders("AAPL")
    assert len(calls) == 1
    assert calls[0]["function"] == "INSIDER_TRANSACTIONS"
    assert calls[0]["from"] == days_ago(insider_service.LOOKBACK_DAYS + 7)


def test_stock_with_no_filings_gives_an_empty_result(monkeypatch):
    fake_av(monkeypatch, [])
    result = insider_service.get_insiders("PRE")
    assert result["transactions"] == [] and result["summary"]["signal"] == "none"
    assert "No insider filings found" in result["summary"]["headline"]


def test_old_filings_only_counts_as_no_recent_filings(monkeypatch):
    fake_av(monkeypatch, [row(ago=400)])  # e.g. a ticker whose data stops years ago
    assert "No insider filings found" in insider_service.get_insiders("BHVN")["summary"]["headline"]


def test_only_grants_and_gifts_say_no_open_market_trades(monkeypatch):
    fake_av(monkeypatch, [row(code="A", ago=3), row(code="G", ago=4)])
    result = insider_service.get_insiders("AAPL")
    assert result["summary"]["headline"].startswith("No open-market insider buys or sells")


# ---------------- The route ----------------


def test_route(client, monkeypatch):
    fake_av(monkeypatch, [row()])
    response = client.get("/api/stocks/aapl/insiders")
    assert response.status_code == 200
    assert response.json()["summary"]["signal"] == "buying"


def test_route_needs_login(logged_out_client):
    assert logged_out_client.get("/api/stocks/AAPL/insiders").status_code in (401, 403)


def test_route_rejects_a_bad_symbol(client):
    assert client.get("/api/stocks/BAD!SYM/insiders").status_code == 400


def test_route_maps_an_outage_to_502(client, monkeypatch):
    monkeypatch.setattr(av, "_send", lambda params: (200, json.dumps({"Information": "rate limit"})))
    assert client.get("/api/stocks/AAPL/insiders").status_code == 502
