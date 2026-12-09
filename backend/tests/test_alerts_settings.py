# Tests that the stock alert check respects Notification Settings (PROF-02 + ALERT-01):
# with stock alerts off no alert is made; with them on, a big move makes exactly one.
# Firestore and Alpha Vantage are faked, so no network or Google login is needed.

import importlib
import sys
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest
from fastapi import APIRouter
from google.cloud.firestore import DELETE_FIELD

UID = "test-user"
TODAY = datetime.now(ZoneInfo("America/New_York")).date().isoformat()


class FakeSnapshot:
    def __init__(self, doc_id, data):
        self.id = doc_id
        self._data = data
        self.exists = data is not None

    def to_dict(self):
        return dict(self._data) if self._data is not None else None


class FakeDocRef:
    """A Firestore document: get / set / update / delete, plus sub-collections."""

    def __init__(self, store, doc_id):
        self.store, self.id = store, doc_id

    def get(self):
        return FakeSnapshot(self.id, self.store.get(self.id))

    def set(self, data, merge=False):
        data = {
            k: (datetime.now(UTC) if k == "time" else v) for k, v in data.items()
        }  # stands in for the server timestamp
        if merge:
            self.store.setdefault(self.id, {}).update(data)
        else:
            self.store[self.id] = data

    def update(self, data):
        for key, value in data.items():
            if value is DELETE_FIELD:  # Firestore's "remove this field"
                self.store[self.id].pop(key, None)
            else:
                self.store[self.id][key] = value

    def delete(self):
        self.store.pop(self.id, None)


class FakeCollection:
    def __init__(self, store, sub=None):
        self.store, self.sub = store, sub if sub is not None else {}

    def document(self, doc_id):
        ref = FakeDocRef(self.store, doc_id)
        ref.collection = lambda name: self.sub.setdefault(
            (doc_id, name), FakeCollection({})
        )
        return ref

    def stream(self):
        docs = []
        for doc_id, data in self.store.items():
            snap = FakeSnapshot(doc_id, data)
            snap.reference = FakeDocRef(self.store, doc_id)
            docs.append(snap)
        return docs

    # queries used by the alerts code: ordering and limits do not matter for these tests
    def order_by(self, *args, **kwargs):
        return self

    def limit(self, n):
        return self


class FakeDb:
    def __init__(self):
        self.users = {}
        self.sub = {}

    def collection(self, name):
        assert name == "users"
        return FakeCollection(self.users, self.sub)


@pytest.fixture
def main(monkeypatch):
    """app.main with Firestore, Firebase login and the heavy sentiment model faked out."""
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "test-project")
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "test-key")
    monkeypatch.setitem(
        sys.modules,
        "app.routers.sentiment_analysis",
        SimpleNamespace(router=APIRouter()),
    )
    with patch("google.cloud.firestore.Client"), patch("app.deps.init_firebase"):
        sys.modules.pop("app.main", None)
        module = importlib.import_module("app.main")
    module.init_firebase = lambda: None
    yield module
    sys.modules.pop("app.main", None)


@pytest.fixture
def db(main, monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(main, "db", fake)
    return fake


def add_stock(db, symbol="AAPL", base_price=100.0):
    """A watchlist stock added today at base_price (so today's price is the reference)."""
    watchlist = db.sub.setdefault((UID, "watchlist"), FakeCollection({}))
    watchlist.store[symbol] = {
        "symbol": symbol,
        "alertBasePrice": base_price,
        "alertBaseDate": TODAY,
        "upAlertSentToday": False,
        "downAlertSentToday": False,
    }
    db.users.setdefault(UID, {})


def set_price(main, monkeypatch, symbol, price):
    response = MagicMock()
    response.json.return_value = {"data": [{"symbol": symbol, "close": str(price)}]}
    fake_get = MagicMock(return_value=response)
    monkeypatch.setattr(main.httpx, "get", fake_get)
    return fake_get


def run_alert_check(main):
    return main.get_alerts(limit=10, user={"uid": UID})


def test_a_big_move_makes_an_alert_when_stock_alerts_are_on(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 110.0)  # +10%, well past the threshold

    alerts = run_alert_check(main)

    assert [a["symbol"] for a in alerts] == ["AAPL"]
    assert alerts[0]["direction"] == "up"


def test_no_alert_is_made_when_stock_alerts_are_off(main, db, monkeypatch):
    """PROF-02 AC 3: stock alerts off -> a watchlist stock passes the threshold -> nothing."""
    add_stock(db, "AAPL", 100.0)
    db.users[UID] = {"notificationSettings": {"stockAlerts": False}}
    fake_get = set_price(main, monkeypatch, "AAPL", 110.0)

    alerts = run_alert_check(main)

    assert alerts == []
    assert (UID, "alerts") not in db.sub or not db.sub[(UID, "alerts")].store
    fake_get.assert_not_called()  # prices are not even fetched while alerts are off


def test_turning_alerts_back_on_makes_alerts_again(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    db.users[UID] = {"notificationSettings": {"stockAlerts": False}}
    set_price(main, monkeypatch, "AAPL", 110.0)
    assert run_alert_check(main) == []

    db.users[UID] = {"notificationSettings": {"stockAlerts": True}}
    assert [a["symbol"] for a in run_alert_check(main)] == ["AAPL"]


def test_a_small_move_makes_no_alert(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 100.2)  # +0.2%, under the threshold

    assert run_alert_check(main) == []


def test_the_same_move_only_alerts_once_a_day(main, db, monkeypatch):
    """ALERT-01 AC 3: the stock keeps moving, but no second alert for the same move."""
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 110.0)
    run_alert_check(main)

    set_price(main, monkeypatch, "AAPL", 115.0)  # keeps climbing
    alerts = run_alert_check(main)

    assert len(alerts) == 1


def test_a_big_drop_makes_a_down_alert(main, db, monkeypatch):
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 90.0)

    alerts = run_alert_check(main)

    assert [a["direction"] for a in alerts] == ["down"]


def test_the_threshold_is_one_changeable_value(main):
    assert isinstance(main.ALERT_THRESHOLD_PERCENT, float)


def test_a_settings_read_failure_makes_no_alert(main, db, monkeypatch):
    """If the user's settings cannot be read, stay quiet rather than risk ignoring them."""
    add_stock(db, "AAPL", 100.0)
    set_price(main, monkeypatch, "AAPL", 110.0)

    def broken(*args, **kwargs):
        raise RuntimeError("Firestore is down")

    monkeypatch.setattr(main, "should_notify", broken)

    with pytest.raises(RuntimeError):
        run_alert_check(main)
    assert (UID, "alerts") not in db.sub or not db.sub[(UID, "alerts")].store
