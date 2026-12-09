# Tests for the Profile API: account info (PROF-01), notification settings (PROF-02)
# and the should_notify() check the alert service must use. Firestore is replaced by a
# small in-memory fake, so no network or Google login is needed.

import pytest

from app.deps import get_current_user, get_db
from app.services import notification_settings

UID = "test-user"


class FakeSnapshot:
    def __init__(self, data):
        self._data = data
        self.exists = data is not None

    def to_dict(self):
        return dict(self._data) if self._data is not None else None


class FakeDocument:
    def __init__(self, store, uid, broken):
        self.store, self.uid, self.broken = store, uid, broken

    def get(self):
        if self.broken:
            raise RuntimeError("Firestore is down")
        return FakeSnapshot(self.store.get(self.uid))

    def set(self, data, merge=False):
        if self.broken:
            raise RuntimeError("Firestore is down")
        if merge:
            self.store.setdefault(self.uid, {}).update(data)
        else:
            self.store[self.uid] = dict(data)


class FakeDb:
    """Just enough of Firestore: db.collection("users").document(uid).get() / .set()."""

    def __init__(self):
        self.users = {}
        self.broken = False

    def collection(self, name):
        assert name == "users"
        return self

    def document(self, uid):
        return FakeDocument(self.users, uid, self.broken)


@pytest.fixture
def db():
    return FakeDb()


@pytest.fixture
def account_client(app, client, db):
    """The shared logged-in client, with the fake Firestore plugged in."""
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": UID,
        "email": "ada@example.com",
        "name": "Token Name",
    }
    return client


# ---------------- PROF-01: account info ----------------


def test_account_shows_name_and_email(account_client, db):
    db.users[UID] = {"firstName": "Ada", "lastName": "Lovelace", "email": "ada@example.com"}
    res = account_client.get("/api/me")
    assert res.status_code == 200
    assert res.json() == {"uid": UID, "name": "Ada Lovelace", "email": "ada@example.com"}


def test_account_falls_back_to_the_login_token_name(account_client):
    res = account_client.get("/api/me")
    assert res.json()["name"] == "Token Name"


def test_account_still_works_when_firestore_is_down(account_client, db):
    db.broken = True
    res = account_client.get("/api/me")
    assert res.status_code == 200
    assert res.json()["email"] == "ada@example.com"


def test_account_never_returns_a_password_or_hash(account_client, db):
    # Even if secrets somehow ended up on the user document, they must not come back
    db.users[UID] = {
        "firstName": "Ada",
        "lastName": "Lovelace",
        "password": "hunter2",
        "passwordHash": "abc123",
        "notificationSettings": {"stockAlerts": True},
    }
    body = account_client.get("/api/me").json()
    assert set(body) == {"uid", "name", "email"}
    assert "hunter2" not in str(body)
    assert "abc123" not in str(body)


def test_account_needs_login(logged_out_client):
    assert logged_out_client.get("/api/me").status_code == 401


# ---------------- PROF-02: notification settings ----------------


def test_settings_default_to_everything_on(account_client):
    res = account_client.get("/api/me/notification-settings")
    assert res.status_code == 200
    assert res.json() == {"stockAlerts": True, "newsAlerts": True}


def test_changing_a_toggle_saves_it(account_client, db):
    res = account_client.put("/api/me/notification-settings", json={"stockAlerts": False})
    assert res.status_code == 200
    assert res.json() == {"stockAlerts": False, "newsAlerts": True}
    assert db.users[UID]["notificationSettings"]["stockAlerts"] is False


def test_price_and_news_toggles_are_separate(account_client):
    """Turning news alerts off leaves price alerts on, and the other way round."""
    res = account_client.put("/api/me/notification-settings", json={"newsAlerts": False})
    assert res.json() == {"stockAlerts": True, "newsAlerts": False}
    res = account_client.put("/api/me/notification-settings", json={"stockAlerts": False})
    assert res.json() == {"stockAlerts": False, "newsAlerts": False}
    res = account_client.put("/api/me/notification-settings", json={"newsAlerts": True})
    assert res.json() == {"stockAlerts": False, "newsAlerts": True}


def test_saved_settings_are_still_there_next_time(account_client):
    """AC 2: log out, log back in -> the same settings (they live on the account)."""
    account_client.put("/api/me/notification-settings", json={"stockAlerts": False})
    res = account_client.get("/api/me/notification-settings")
    assert res.json() == {"stockAlerts": False, "newsAlerts": True}
    account_client.put("/api/me/notification-settings", json={"stockAlerts": True})
    res = account_client.get("/api/me/notification-settings")
    assert res.json() == {"stockAlerts": True, "newsAlerts": True}


def test_saving_settings_keeps_the_rest_of_the_account(account_client, db):
    db.users[UID] = {"firstName": "Ada", "lastName": "Lovelace"}
    account_client.put("/api/me/notification-settings", json={"stockAlerts": False})
    assert db.users[UID]["firstName"] == "Ada"
    assert db.users[UID]["lastName"] == "Lovelace"


def test_settings_reject_unknown_or_wrong_values(account_client):
    assert (
        account_client.put("/api/me/notification-settings", json={"nope": True}).status_code == 422
    )
    # only real alert types are accepted
    assert (
        account_client.put("/api/me/notification-settings", json={"emailDigest": False}).status_code
        == 422
    )
    assert (
        account_client.put(
            "/api/me/notification-settings", json={"newsAlerts": "maybe"}
        ).status_code
        == 422
    )
    assert (
        account_client.put(
            "/api/me/notification-settings", json={"stockAlerts": "maybe"}
        ).status_code
        == 422
    )


def test_settings_errors_do_not_leak_details(account_client, db):
    db.broken = True
    res = account_client.get("/api/me/notification-settings")
    assert res.status_code == 503
    assert "Firestore" not in res.text
    res = account_client.put("/api/me/notification-settings", json={"stockAlerts": False})
    assert res.status_code == 503


def test_settings_need_login(logged_out_client):
    assert logged_out_client.get("/api/me/notification-settings").status_code == 401
    assert (
        logged_out_client.put("/api/me/notification-settings", json={"stockAlerts": False})
    ).status_code == 401


def test_settings_are_per_user(app, account_client, db):
    account_client.put("/api/me/notification-settings", json={"stockAlerts": False})
    app.dependency_overrides[get_current_user] = lambda: {"uid": "someone-else"}
    res = account_client.get("/api/me/notification-settings")
    assert res.json() == {"stockAlerts": True, "newsAlerts": True}


# ---------------- should_notify: the check the alert service must use ----------------


def test_should_notify_is_true_by_default(db):
    assert notification_settings.should_notify(UID, "stockAlerts", db) is True


def test_alerts_off_means_no_notification(db):
    """PROF-02 AC 3: with stock alerts off, a stock alert must not be sent."""
    notification_settings.save_settings(UID, {"stockAlerts": False}, db)
    assert notification_settings.should_notify(UID, "stockAlerts", db) is False


def test_turning_alerts_back_on_sends_again(db):
    notification_settings.save_settings(UID, {"stockAlerts": False}, db)
    notification_settings.save_settings(UID, {"stockAlerts": True}, db)
    assert notification_settings.should_notify(UID, "stockAlerts", db) is True


def test_should_notify_rejects_a_misspelled_alert_type(db):
    with pytest.raises(ValueError):
        notification_settings.should_notify(UID, "stockAlert", db)


def test_bad_saved_values_fall_back_to_defaults(db):
    db.users[UID] = {"notificationSettings": {"stockAlerts": "no"}}
    assert notification_settings.get_settings(UID, db) == {"stockAlerts": True, "newsAlerts": True}


def test_leftover_settings_for_removed_alert_types_are_ignored(db):
    db.users[UID] = {"notificationSettings": {"stockAlerts": False, "emailDigest": False}}
    assert notification_settings.get_settings(UID, db) == {"stockAlerts": False, "newsAlerts": True}


def test_should_notify_checks_news_alerts_separately(db):
    notification_settings.save_settings(UID, {"newsAlerts": False}, db)
    assert notification_settings.should_notify(UID, "newsAlerts", db) is False
    assert notification_settings.should_notify(UID, "stockAlerts", db) is True
