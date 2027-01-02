"""User management for admins, and each user's own account."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import avatars, users
from app.auth import COOKIE, get_system_db, require_admin, require_user
from app.db import system_session
from app.i18n import tr
from app.models import User, UserIdentity

router = APIRouter(prefix="/api")

Role = Literal["admin", "member"]


def _public(u: User) -> dict:
    """What an admin sees: the account, never health data."""
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "active": u.active, "created_at": u.created_at, "last_login_at": u.last_login_at}


def _find(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404)
    return user


def _keep_an_admin(db: Session, user: User) -> None:
    try:
        users.require_other_admin(db, user)
    except users.LastAdmin as exc:
        raise HTTPException(400, str(exc)) from None


class InviteIn(BaseModel):
    email: str = Field(max_length=254, pattern=r"^\s*[^@\s]+@[^@\s]+\s*$")
    role: Role = "member"


class UserIn(BaseModel):
    role: Role | None = None
    active: bool | None = None


@router.get("/users")
def list_users(db: Session = Depends(get_system_db)):
    return [_public(u) for u in db.query(User).order_by(User.id)]


@router.post("/users", responses={409: {"description": "Already invited"}})
def invite(body: InviteIn, db: Session = Depends(get_system_db)):
    """Allow this email to sign in. No message is sent."""
    user = User(email=users.normalize_email(body.email), role=body.role)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, tr("users.already_invited")) from None
    db.refresh(user)
    return _public(user)


@router.patch("/users/{user_id}")
def change_user(user_id: int, body: UserIn, db: Session = Depends(get_system_db)):
    user = _find(db, user_id)
    if body.role == "member" or body.active is False:
        _keep_an_admin(db, user)
    if body.role is not None:
        user.role = body.role
    if body.active is not None:
        user.active = body.active
    db.commit()
    return _public(user)


@router.delete("/users/{user_id}", responses={400: {"description": "Admins cannot delete themselves here"}})
def delete_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_system_db)):
    """Delete the account and all its data."""
    if user_id == admin.id:
        raise HTTPException(400, tr("users.delete_self"))
    db.delete(_find(db, user_id))
    db.commit()
    return {"ok": True}


@router.get("/account")
def account(me: User = Depends(require_user)):
    """Your own profile and how you sign in."""
    with system_session() as db:
        identities = db.query(UserIdentity).filter(UserIdentity.user_id == me.id).order_by(UserIdentity.created_at)
        sign_ins = [{"issuer": i.issuer, "linked_at": i.created_at} for i in identities]
    return {**_public(me), "avatar": avatars.url_for(me), "identities": sign_ins}


@router.get("/account/avatar")
def account_avatar(me: User = Depends(require_user)):
    with system_session() as db:
        user = db.get(User, me.id)
        data, kind = user.avatar, user.avatar_type
    if not data or not kind:
        raise HTTPException(404)
    # The URL holds a hash of the picture, so a new picture gets a new URL.
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}
    return Response(data, media_type=kind, headers=headers)


@router.post("/account/sign-out-everywhere")
def sign_out_everywhere(response: Response, me: User = Depends(require_user)):
    """End every session of this user, also on other devices and in stolen cookies."""
    with system_session() as db:
        db.get(User, me.id).session_version += 1
        db.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}


class AccountIn(BaseModel):
    ai_reviews_enabled: bool


@router.put("/account")
def change_account(body: AccountIn, me: User = Depends(require_user)):
    with system_session() as db:
        db.get(User, me.id).ai_reviews_enabled = body.ai_reviews_enabled
        db.commit()
    return {"ai_reviews_enabled": body.ai_reviews_enabled}


class DeleteAccountIn(BaseModel):
    email: str


@router.post("/account/delete", responses={400: {"description": "The email address does not match"}})
def delete_account(body: DeleteAccountIn, response: Response, me: User = Depends(require_user)):
    """Delete your own account and all its data. The email confirms that it is on purpose."""
    if users.normalize_email(body.email) != me.email:
        raise HTTPException(400, tr("users.email_mismatch"))
    with system_session() as db:
        user = _find(db, me.id)
        _keep_an_admin(db, user)
        db.delete(user)
        db.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}
