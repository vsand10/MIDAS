# API routes for the Profile screen: account info (PROF-01) and notification settings (PROF-02)

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from app.deps import get_current_user, get_db
from app.services import notification_settings

logger = logging.getLogger(__name__)

# Every route in this file requires a logged-in user
router = APIRouter(
    prefix="/api/me",
    tags=["account"],
    dependencies=[Depends(get_current_user)],
)


def display_name(profile: dict, claims: dict) -> str:
    """The user's full name: the saved first and last name, else the name on the login token."""
    first = str(profile.get("firstName") or "").strip()
    last = str(profile.get("lastName") or "").strip()
    return f"{first} {last}".strip() or str(claims.get("name") or "").strip()


@router.get("")
def get_account(user: dict = Depends(get_current_user), db=Depends(get_db)):
    """Who is signed in. Built field by field so nothing else (such as a password or hash)
    can ever end up in the response, even if more data is added to the account later."""
    try:
        snapshot = db.collection("users").document(user["uid"]).get()
        profile = (snapshot.to_dict() if snapshot.exists else {}) or {}
    except Exception:
        # The name can also come from the login token, so a Firestore problem alone
        # should not stop the Profile screen from showing the account.
        logger.exception("Could not read the user profile")
        profile = {}

    return {
        "uid": user["uid"],
        "name": display_name(profile, user),
        "email": user.get("email") or profile.get("email") or "",
    }


class NotificationSettingsUpdate(BaseModel):
    """Only the toggles being changed need to be sent. Unknown names are rejected."""

    model_config = ConfigDict(extra="forbid")

    stockAlerts: bool | None = None
    newsAlerts: bool | None = None


@router.get("/notification-settings")
def get_notification_settings(user: dict = Depends(get_current_user), db=Depends(get_db)):
    try:
        return notification_settings.get_settings(user["uid"], db)
    except Exception:
        logger.exception("Could not load notification settings")
        raise HTTPException(
            status_code=503, detail="Could not load notification settings"
        ) from None


@router.put("/notification-settings")
def update_notification_settings(
    update: NotificationSettingsUpdate,
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    changes = update.model_dump(exclude_none=True)
    try:
        return notification_settings.save_settings(user["uid"], changes, db)
    except Exception:
        logger.exception("Could not save notification settings")
        raise HTTPException(
            status_code=503, detail="Could not save notification settings"
        ) from None
