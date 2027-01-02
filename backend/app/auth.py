"""Sign-in (single sign-on or the owner's password) with a signed session cookie, and the dependencies that tell routes who is calling."""

import logging
import time
from collections import defaultdict
from collections.abc import Iterator

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import avatars, oidc, users
from app.config import get_settings
from app.db import open_session, system_session
from app.i18n import tr
from app.models import User

log = logging.getLogger(__name__)

COOKIE = "session"
# Lives only while the browser is at the identity provider.
FLOW_COOKIE = "oidc_flow"
FLOW_PATH = "/api/auth"
FLOW_MAX_AGE_S = 10 * 60
MAX_FAILURES = 5
# Per username from all addresses together, because an address can be faked or shared.
MAX_FAILURES_PER_USERNAME = 20
LOCKOUT_S = 15 * 60
# Fake addresses must not fill the memory.
MAX_TRACKED = 10_000

router = APIRouter(prefix="/api/auth")
_hasher = PasswordHasher()
_failures: dict[tuple[str, str], list[float]] = defaultdict(list)


def _serializer(salt: str = "session") -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt=salt)


def require_user(session: str | None = Cookie(default=None)) -> User:
    """The signed-in user, read from the database each time, so disabling a user works at once."""
    if not session:
        raise HTTPException(status_code=401, detail=tr("auth.not_logged_in"))
    try:
        payload = _serializer().loads(session, max_age=get_settings().session_max_age_s)
    except BadSignature:
        payload = {}
    user_id = payload.get("uid")
    with system_session() as db:
        user = db.get(User, user_id) if user_id is not None else None
    # "Sign out everywhere" raises the version, which ends every session signed before.
    if user is None or not user.active or payload.get("sv", 0) != user.session_version:
        raise HTTPException(status_code=401, detail=tr("auth.session_expired"))
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != users.ADMIN:
        raise HTTPException(status_code=403, detail=tr("auth.admin_only"))
    return user


def get_db(user: User = Depends(require_user)) -> Iterator[Session]:
    """A session that only sees the signed-in user's data."""
    db = open_session(user.id)
    try:
        yield db
    finally:
        db.close()


def get_system_db(_: User = Depends(require_admin)) -> Iterator[Session]:
    """A session that sees all users. Admin routes only."""
    with system_session() as db:
        yield db


def start_session(response: Response, user: User) -> None:
    s = get_settings()
    response.set_cookie(
        COOKIE,
        _serializer().dumps({"uid": user.id, "sv": user.session_version}),
        max_age=s.session_max_age_s,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
    )


class Login(BaseModel):
    username: str
    password: str


def _check_password(username: str, password: str) -> bool:
    s = get_settings()
    try:
        return username == s.admin_username and _hasher.verify(s.admin_password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _forget_old_failures(now: float) -> None:
    for key in [k for k, times in _failures.items() if not times or now - times[-1] >= LOCKOUT_S]:
        del _failures[key]
    # Still full: drop single addresses, keep the per-username counts.
    if len(_failures) > MAX_TRACKED:
        for key in [k for k in _failures if k[0] != "*"]:
            del _failures[key]


@router.post("/login", responses={401: {"description": "Wrong username or password"}, 403: {"description": "Password login is off or has no admin"}, 429: {"description": "Too many attempts"}})
def login(body: Login, request: Request, response: Response):
    """The owner's password login."""
    if not get_settings().password_login_enabled:
        raise HTTPException(status_code=403, detail=tr("auth.form_off"))
    username = body.username[:64]
    source = (request.client.host if request.client else "?", username)
    everywhere = ("*", username)
    now = time.time()
    for key in (source, everywhere):
        _failures[key] = [t for t in _failures[key] if now - t < LOCKOUT_S]
    if len(_failures[source]) >= MAX_FAILURES or len(_failures[everywhere]) >= MAX_FAILURES_PER_USERNAME:
        raise HTTPException(status_code=429, detail=tr("auth.too_many_attempts"))
    if not _check_password(body.username, body.password):
        if len(_failures) > MAX_TRACKED:
            _forget_old_failures(now)
        _failures[source].append(now)
        _failures[everywhere].append(now)
        raise HTTPException(status_code=401, detail=tr("auth.wrong_login"))
    _failures.pop(source, None)
    _failures.pop(everywhere, None)
    with system_session() as db:
        user = users.owner(db)
        if user is None:
            raise HTTPException(status_code=403, detail=tr("auth.no_admin"))
        user.last_login_at = func.now()
        db.commit()
    start_session(response, user)
    return {"ok": True}


@router.get("/methods")
def methods():
    """What the sign-in page should offer."""
    return {"sso": oidc.enabled(), "password": get_settings().password_login_enabled}


def _login_failed(reason: str) -> RedirectResponse:
    response = RedirectResponse(f"/?login_error={reason}", status_code=303)
    response.delete_cookie(FLOW_COOKIE, path=FLOW_PATH)
    return response


@router.get("/login/sso")
def sso_start():
    if not oidc.enabled():
        raise HTTPException(status_code=404)
    try:
        url, flow = oidc.start()
    except (oidc.OidcError, httpx.HTTPError, ValueError):
        log.exception("could not start single sign-on")
        return _login_failed("unavailable")
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(
        FLOW_COOKIE,
        _serializer(FLOW_COOKIE).dumps(flow),
        max_age=FLOW_MAX_AGE_S,
        path=FLOW_PATH,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",  # Sent when the identity provider sends the browser back.
    )
    return response


@router.get("/callback")
def sso_callback(code: str = "", state: str = "", oidc_flow: str | None = Cookie(default=None)):
    if not oidc.enabled():
        raise HTTPException(status_code=404)
    try:
        flow = _serializer(FLOW_COOKIE).loads(oidc_flow or "", max_age=FLOW_MAX_AGE_S)
    except BadSignature:
        return _login_failed("expired")
    if not code:  # Cancelled or refused at the identity provider.
        return _login_failed("cancelled")
    try:
        identity = oidc.finish(code, state, flow)
    except (oidc.OidcError, httpx.HTTPError, ValueError) as exc:
        log.warning("single sign-on failed: %s", exc)
        return _login_failed("failed")
    with system_session() as db:
        user = users.for_identity(db, identity)
    if user is None:
        return _login_failed("not_invited")
    avatars.refresh(user.id, identity.picture)
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(FLOW_COOKIE, path=FLOW_PATH)
    start_session(response, user)
    return response


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(require_user)):
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "ai_reviews_enabled": user.ai_reviews_enabled,
        "avatar": avatars.url_for(user),
    }
