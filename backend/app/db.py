"""Database sessions, scoped to one user.

Every session belongs to a user (`user_session`) or is explicitly the system's
(`system_session`); there is no third kind. In a user session:
- ORM reads, updates and deletes only see that user's rows,
- `get()` completes composite keys with the user id,
- new rows get the user id, and rows of another user cannot be written,
- tables marked `SystemOnly` cannot be used at all,
- raw SQL and Core statements are refused, because they would not be filtered.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import ForeignKey, create_engine, event, false, select
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    ORMExecuteState,
    Session,
    mapped_column,
    sessionmaker,
    with_loader_criteria,
)

from app.config import get_settings


class Base(DeclarativeBase):
    pass


class UserOwned:
    """A row that belongs to one user."""

    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)


class UserKeyed(UserOwned):
    """A row identified by its user plus one more key, such as the day."""

    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True, sort_order=-1)


class ActivityChild:
    """A row that belongs to a user through its activity."""

    activity_id: Mapped[int]


class SystemOnly:
    """A row that user sessions must not touch: accounts and raw webhook payloads."""


class ScopedSession(Session):
    def __init__(self, *args: Any, user_id: int | None = None, system: bool = False, **kwargs: Any):
        if system == (user_id is not None):
            raise ValueError("A session needs either a user id or system=True")
        super().__init__(*args, **kwargs)
        self.user_id = user_id

    def get(self, entity: Any, ident: Any, **kwargs: Any) -> Any:
        """`get(Sleep, day)` means this user's row for that day."""
        if self.user_id is not None and issubclass(entity, UserKeyed):
            key = next(c.key for c in entity.__mapper__.primary_key if c.key != "user_id")
            ident = {"user_id": self.user_id, key: ident}
        return super().get(entity, ident, **kwargs)


@event.listens_for(ScopedSession, "do_orm_execute")
def _only_own_rows(state: ORMExecuteState) -> None:
    user_id = state.session.user_id
    # Column and relationship loads start from a row that was already checked.
    if user_id is None or state.is_column_load or state.is_relationship_load:
        return
    if not state.is_orm_statement:
        raise PermissionError("Only ORM statements are filtered by user; use one, or a system session")
    if state.is_insert:
        raise RuntimeError("Add objects to the session instead of using insert(): insert() skips the owner check")
    if any(issubclass(m.class_, SystemOnly) for m in state.all_mappers):
        raise PermissionError("This table needs a system session")
    from app.models import Activity

    own_activities = select(Activity.id).where(Activity.user_id == user_id)
    state.statement = state.statement.options(
        with_loader_criteria(UserOwned, lambda cls: cls.user_id == user_id, include_aliases=True),
        # Also covers statements that name no mapper, such as select(count()).select_from(...).
        with_loader_criteria(SystemOnly, lambda cls: false(), include_aliases=True),
        *(
            with_loader_criteria(cls, cls.activity_id.in_(own_activities), include_aliases=True)
            for cls in (m.class_ for m in Base.registry.mappers)
            if issubclass(cls, ActivityChild)
        ),
    )


@event.listens_for(ScopedSession, "before_flush")
def _set_owner(session: ScopedSession, _context: Any, _instances: Any) -> None:
    if session.user_id is None:
        return
    for obj in session.new:
        if isinstance(obj, UserOwned) and obj.user_id is None:
            obj.user_id = session.user_id
    for obj in (*session.new, *session.dirty, *session.deleted):
        if isinstance(obj, UserOwned) and obj.user_id != session.user_id:
            raise PermissionError(f"{type(obj).__name__} belongs to another user")
        if isinstance(obj, SystemOnly):
            raise PermissionError(f"{type(obj).__name__} needs a system session")
    _check_children(session)


def _check_children(session: ScopedSession) -> None:
    """New child rows must point at this user's activities. A child added through its parent has no id yet."""
    from app.models import Activity

    wanted = {obj.activity_id for obj in session.new if isinstance(obj, ActivityChild) and obj.activity_id is not None}
    if not wanted:
        return
    with session.no_autoflush:
        found = {i for (i,) in session.query(Activity.id).filter(Activity.id.in_(wanted))}
    if wanted - found:
        raise PermissionError("The activity belongs to another user")


_engine = None
_sessions: sessionmaker | None = None


def init_engine(url: str | None = None):
    global _engine, _sessions
    url = url or get_settings().database_url
    sqlite = url.startswith("sqlite")
    kwargs = {"connect_args": {"check_same_thread": False}} if sqlite else {"pool_pre_ping": True}
    _engine = create_engine(url, **kwargs)
    if sqlite:  # Tests: SQLite ignores foreign keys unless asked.
        event.listen(_engine, "connect", lambda conn, _record: conn.execute("PRAGMA foreign_keys=ON"))
    _sessions = sessionmaker(bind=_engine, class_=ScopedSession, expire_on_commit=False)
    return _engine


def get_engine():
    if _engine is None:
        init_engine()
    return _engine


def open_session(user_id: int) -> ScopedSession:
    """A session for one user's data. The caller closes it."""
    get_engine()
    return _sessions(user_id=user_id)


@contextmanager
def user_session(user_id: int) -> Iterator[ScopedSession]:
    db = open_session(user_id)
    try:
        yield db
    finally:
        db.close()


@contextmanager
def system_session() -> Iterator[ScopedSession]:
    """Sees every user's rows. Only for sign-in, user management, webhook routing and maintenance."""
    get_engine()
    db = _sessions(system=True)
    try:
        yield db
    finally:
        db.close()
