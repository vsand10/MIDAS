# Firebase setup and the login check that protected API routes depend on

import os
from functools import lru_cache

import firebase_admin
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth, credentials
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore

bearer = HTTPBearer(auto_error=False)

class NoKeyCredential(credentials.Base):
    """Placeholder so token checking works without a service account key.

    Verifying a login token only needs Google's public keys, but firebase-admin
    still asks for a credential when it starts. This hands it an empty one.
    It cannot be used for Firestore or other admin actions.
    """

    def get_credential(self):
        return AnonymousCredentials()

def init_firebase() -> None:
    """Start the Firebase Admin SDK once.

    - Key file (GOOGLE_APPLICATION_CREDENTIALS): full admin access.
    - Local development with the Firestore emulator: no key needed, token checking only.
    - Anywhere else (Cloud Run): the service's own Google identity.
    """
    try:
        firebase_admin.get_app()
    except ValueError:
        key = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        if key:
            cred = credentials.Certificate(key)
        elif os.getenv("FIRESTORE_EMULATOR_HOST"):
            cred = NoKeyCredential()
        else:
            cred = credentials.ApplicationDefault()
        firebase_admin.initialize_app(
            cred, options={"projectId": os.environ["FIREBASE_PROJECT_ID"]}
        )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> dict:
    """Verify the Firebase ID token and return its claims (uid, email, ...)."""
    if creds is None:
        raise HTTPException(status_code=401, detail="Missing authentication token")
    try:
        return auth.verify_id_token(creds.credentials)
    except auth.CertificateFetchError:
        raise HTTPException(
            status_code=503, detail="Could not reach Google to verify login"
        ) from None
    except (ValueError, auth.InvalidIdTokenError):
        # InvalidIdTokenError also covers expired and revoked tokens
        raise HTTPException(
            status_code=401, detail="Invalid or expired token"
        ) from None


@lru_cache(maxsize=1)
def get_db():
    """The Firestore connection, created the first time it is needed (so tests and tools
    that import this file never need Google credentials)."""
    return firestore.Client(project=os.getenv("FIREBASE_PROJECT_ID"))
