"""Garmin Connect Developer Program OAuth 2.0 (PKCE) connect flow and token storage.

Endpoints are configurable in `Settings`; confirm them against the Garmin
developer portal docs once your program application is approved.
"""

import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crypto import decrypt, encrypt
from app.db import ScopedSession
from app.ingest.normalize import utc_now
from app.models import GarminAccount

REFRESH_MARGIN = timedelta(minutes=5)


def redirect_uri() -> str:
    return get_settings().public_base_url.rstrip("/") + "/garmin/callback"


def get_account(db: ScopedSession) -> GarminAccount:
    """The Garmin account of the session's user. `db` must be a user session."""
    if db.user_id is None:
        raise RuntimeError("A Garmin account needs a user session")
    account = db.query(GarminAccount).one_or_none()
    if account is None:
        try:
            with db.begin_nested():
                account = GarminAccount()
                db.add(account)
        except IntegrityError:  # Another request created it just now.
            account = db.query(GarminAccount).one()
    return account


def start_connect(db: Session) -> str:
    s = get_settings()
    if not s.garmin_client_id:
        raise RuntimeError("GARMIN_CLIENT_ID is not set")
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    account = get_account(db)
    account.oauth_state, account.oauth_verifier = state, verifier
    db.commit()
    query = urlencode(
        {
            "response_type": "code",
            "client_id": s.garmin_client_id,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "redirect_uri": redirect_uri(),
            "state": state,
        }
    )
    return f"{s.garmin_authorize_url}?{query}"


def _store_tokens(account: GarminAccount, data: dict) -> None:
    account.access_token_enc = encrypt(data["access_token"])
    if data.get("refresh_token"):
        account.refresh_token_enc = encrypt(data["refresh_token"])
    account.access_expires_at = utc_now() + timedelta(seconds=int(data.get("expires_in", 3600)))


def finish_connect(db: Session, code: str, state: str) -> GarminAccount:
    s = get_settings()
    account = get_account(db)
    if not account.oauth_state or not secrets.compare_digest(account.oauth_state, state):
        raise PermissionError("OAuth state mismatch")
    resp = httpx.post(
        s.garmin_token_url,
        data={
            "grant_type": "authorization_code",
            "client_id": s.garmin_client_id,
            "client_secret": s.garmin_client_secret,
            "code": code,
            "code_verifier": account.oauth_verifier,
            "redirect_uri": redirect_uri(),
        },
        timeout=30,
    )
    resp.raise_for_status()
    _store_tokens(account, resp.json())
    account.oauth_state = account.oauth_verifier = None

    headers = {"Authorization": f"Bearer {decrypt(account.access_token_enc)}"}
    user = httpx.get(f"{s.garmin_api_base}/wellness-api/rest/user/id", headers=headers, timeout=30)
    user.raise_for_status()
    account.garmin_user_id = str(user.json()["userId"])
    perms = httpx.get(f"{s.garmin_api_base}/wellness-api/rest/user/permissions", headers=headers, timeout=30)
    if perms.is_success:
        account.permissions = perms.json()
    account.connected = True
    db.commit()
    return account


def access_token(db: Session) -> str:
    """Return a valid access token, refreshing it when close to expiry."""
    s = get_settings()
    account = get_account(db)
    if not account.connected or not account.access_token_enc:
        raise RuntimeError("Garmin account not connected")
    if account.access_expires_at and account.access_expires_at - REFRESH_MARGIN > utc_now():
        return decrypt(account.access_token_enc)
    resp = httpx.post(
        s.garmin_token_url,
        data={
            "grant_type": "refresh_token",
            "client_id": s.garmin_client_id,
            "client_secret": s.garmin_client_secret,
            "refresh_token": decrypt(account.refresh_token_enc),
        },
        timeout=30,
    )
    resp.raise_for_status()
    _store_tokens(account, resp.json())
    db.commit()
    return decrypt(account.access_token_enc)


def disconnect(db: Session) -> None:
    s = get_settings()
    account = get_account(db)
    if account.connected:
        try:
            token = access_token(db)
            httpx.delete(
                f"{s.garmin_api_base}/wellness-api/rest/user/registration",
                headers={"Authorization": f"Bearer {token}"},
                timeout=30,
            )
        except (httpx.HTTPError, RuntimeError):
            pass  # Local disconnect still proceeds.
    account.connected = False
    account.access_token_enc = account.refresh_token_enc = None
    db.commit()
