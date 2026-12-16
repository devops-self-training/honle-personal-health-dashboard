"""Single-user login with a signed session cookie."""

import time
from collections import defaultdict

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel

from app.config import get_settings

COOKIE = "session"
MAX_FAILURES = 5
LOCKOUT_S = 15 * 60

router = APIRouter(prefix="/api/auth")
_hasher = PasswordHasher()
_failures: dict[str, list[float]] = defaultdict(list)


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="session")


def require_user(session: str | None = Cookie(default=None)) -> str:
    if not session:
        raise HTTPException(status_code=401, detail="Not logged in")
    try:
        return _serializer().loads(session, max_age=get_settings().session_max_age_s)["u"]
    except BadSignature:
        raise HTTPException(status_code=401, detail="Session expired") from None


class Login(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    s = get_settings()
    ip = request.client.host if request.client else "?"
    now = time.time()
    _failures[ip] = [t for t in _failures[ip] if now - t < LOCKOUT_S]
    if len(_failures[ip]) >= MAX_FAILURES:
        raise HTTPException(status_code=429, detail="Too many attempts, try again later")
    try:
        ok = body.username == s.admin_username and _hasher.verify(s.admin_password_hash, body.password)
    except (VerifyMismatchError, InvalidHashError):
        ok = False
    if not ok:
        _failures[ip].append(now)
        raise HTTPException(status_code=401, detail="Wrong username or password")
    _failures.pop(ip, None)
    response.set_cookie(
        COOKIE,
        _serializer().dumps({"u": body.username}),
        max_age=s.session_max_age_s,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
    )
    return {"username": body.username}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(session: str | None = Cookie(default=None)):
    return {"username": require_user(session)}
