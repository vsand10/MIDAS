# Notification settings for a user (PROF-02), saved on the user's account in Firestore.
#
# Layout:  users/{uid}  ->  notificationSettings: { stockAlerts: bool, newsAlerts: bool }
#
#   stockAlerts  price alerts (percent move or target price)
#   newsAlerts   new news articles about a watchlist stock
#
# The alert sender calls should_notify(uid, "stockAlerts") / should_notify(uid, "newsAlerts")
# before making an alert of that kind, and makes nothing when it returns False.
# (The key stays "stockAlerts" so settings users already saved keep working.)

from app.deps import get_db

# Every alert type a user can switch on or off. Add a name here to add a new toggle;
# the API, the saved data and should_notify() all pick it up from this one list.
ALERT_TYPES = ("stockAlerts", "newsAlerts")

# A user who never touched the settings gets every alert.
DEFAULTS = {name: True for name in ALERT_TYPES}


def with_defaults(stored) -> dict:
    """Saved settings filled in with defaults. Unknown or non-boolean values are ignored."""
    settings = dict(DEFAULTS)
    if isinstance(stored, dict):
        for name in ALERT_TYPES:
            if isinstance(stored.get(name), bool):
                settings[name] = stored[name]
    return settings


def _user_ref(db, uid: str):
    return db.collection("users").document(uid)


def get_settings(uid: str, db=None) -> dict:
    """The user's notification settings (defaults for anything never saved)."""
    snapshot = _user_ref(db or get_db(), uid).get()
    data = snapshot.to_dict() if snapshot.exists else {}
    return with_defaults((data or {}).get("notificationSettings"))


def save_settings(uid: str, changes: dict, db=None) -> dict:
    """Save the toggles in `changes` (other toggles keep their value). Returns all settings."""
    db = db or get_db()
    current = get_settings(uid, db)
    current.update({name: value for name, value in changes.items() if name in ALERT_TYPES})
    # merge=True keeps the rest of the user document (name, email, ...) untouched
    _user_ref(db, uid).set({"notificationSettings": current}, merge=True)
    return current


def should_notify(uid: str, alert_type: str, db=None) -> bool:
    """True when this user wants this kind of alert. The alert service must check this
    before every send. Raises ValueError for a name that is not in ALERT_TYPES, so a typo
    can never silently skip the check."""
    if alert_type not in ALERT_TYPES:
        raise ValueError(f"Unknown alert type: {alert_type}")
    return get_settings(uid, db)[alert_type]
