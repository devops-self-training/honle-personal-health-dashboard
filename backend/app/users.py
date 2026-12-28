"""Accounts: who may sign in, the first admin, and each user's connector token."""

import hashlib
import secrets

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import User, UserIdentity
from app.oidc import Identity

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


def for_identity(db: Session, identity: Identity) -> User | None:
    """The active user who signed in, or None if nobody invited them.

    The first sign-in links the identity to the invited email. Later ones go by issuer and
    subject only, so a changed email address does not matter.
    """
    known = db.get(UserIdentity, (identity.issuer, identity.subject))
    if known:
        user = db.get(User, known.user_id)
    elif identity.email and identity.email_verified:
        user = db.query(User).filter(User.email == normalize_email(identity.email)).one_or_none()
    else:
        return None
    if user is None or not user.active:
        return None
    if not known:
        db.add(UserIdentity(issuer=identity.issuer, subject=identity.subject, user_id=user.id))
    if identity.name:
        user.name = identity.name[:256]
    user.last_login_at = func.now()
    db.commit()
    return user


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
