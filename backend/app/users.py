"""Accounts: who may sign in, the first admin, and each user's connector token."""

import hashlib
import secrets

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import User

ADMIN = "admin"
MEMBER = "member"


class LastAdmin(ValueError):
    pass


def normalize_email(email: str) -> str:
    return email.strip().lower()


def owner(db: Session) -> User | None:
    """The first admin. The emergency password login signs in as this user."""
    return db.query(User).filter(User.role == ADMIN, User.active.is_(True)).order_by(User.id).first()


def ensure_owner(db: Session) -> None:
    """Create the first admin on an empty install."""
    if db.query(User.id).first():
        return
    s = get_settings()
    email = normalize_email(s.owner_email) or f"{s.admin_username.lower()}@localhost"
    db.add(User(email=email, role=ADMIN, ai_reviews_enabled=True))
    db.commit()


def require_other_admin(db: Session, user: User) -> None:
    """Raise if removing this user's admin rights would leave nobody to manage users."""
    others = db.query(func.count(User.id)).filter(User.role == ADMIN, User.active.is_(True), User.id != user.id).scalar()
    if user.role == ADMIN and not others:
        raise LastAdmin("This is the last admin. Make someone else an admin first.")


# --- connector token: only its hash is stored ---


def _hash(token: str) -> str:
    # The token is 256 random bits, so a fast hash is enough.
    return hashlib.sha256(token.encode()).hexdigest()


def new_mcp_token(db: Session, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    db.get(User, user_id).mcp_token_hash = _hash(token)
    db.commit()
    return token


def user_id_for_mcp_token(db: Session, token: str) -> int | None:
    return db.query(User.id).filter(User.mcp_token_hash == _hash(token), User.active.is_(True)).scalar()
