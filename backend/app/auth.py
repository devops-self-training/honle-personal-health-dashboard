"""Sign-in with a signed session cookie, and the dependencies that tell routes who is calling."""

import time
from collections import defaultdict
from collections.abc import Iterator

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import users
from app.config import get_settings
from app.db import open_session, system_session
from app.models import User

COOKIE = "session"
MAX_FAILURES = 5
LOCKOUT_S = 15 * 60

router = APIRouter(prefix="/api/auth")
_hasher = PasswordHasher()
_failures: dict[tuple[str, str], list[float]] = defaultdict(list)


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="session")


def require_user(session: str | None = Cookie(default=None)) -> User:
    """The signed-in user, read from the database each time, so disabling a user works at once."""
    if not session:
        raise HTTPException(status_code=401, detail="Not logged in")
    try:
        user_id = _serializer().loads(session, max_age=get_settings().session_max_age_s).get("uid")
    except BadSignature:
        user_id = None
    with system_session() as db:
        user = db.get(User, user_id) if user_id is not None else None
    if user is None or not user.active:
        raise HTTPException(status_code=401, detail="Session expired")
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != users.ADMIN:
        raise HTTPException(status_code=403, detail="Only an admin can do this")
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
        _serializer().dumps({"uid": user.id}),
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


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    """The owner's password login."""
    source = (request.client.host if request.client else "?", body.username[:64])
    now = time.time()
    _failures[source] = [t for t in _failures[source] if now - t < LOCKOUT_S]
    if len(_failures[source]) >= MAX_FAILURES:
        raise HTTPException(status_code=429, detail="Too many attempts, try again later")
    if not _check_password(body.username, body.password):
        _failures[source].append(now)
        raise HTTPException(status_code=401, detail="Wrong username or password")
    _failures.pop(source, None)
    with system_session() as db:
        user = users.owner(db)
        if user is None:
            raise HTTPException(status_code=403, detail="There is no active admin account")
        user.last_login_at = func.now()
        db.commit()
    start_session(response, user)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(require_user)):
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role, "ai_reviews_enabled": user.ai_reviews_enabled}
