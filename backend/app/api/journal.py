"""Daily journal: tags and a note per day, and how tagged days relate to the next night."""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import clock
from app.api.common import date_range, row
from app.auth import get_db, require_user
from app.i18n import tr
from app.insights import journal
from app.models import JournalEntry

router = APIRouter(prefix="/api/journal", dependencies=[Depends(require_user)])


class EntryIn(BaseModel):
    tags: list[Literal[journal.TAGS]] = []
    note: str = Field("", max_length=2000)


@router.get("")
def entries(from_: date | None = Query(None, alias="from"), to: date | None = None, db: Session = Depends(get_db)):
    from_, to = date_range(from_, to)
    return [row(e) for e in db.query(JournalEntry).filter(JournalEntry.day.between(from_, to)).order_by(JournalEntry.day.desc())]


@router.get("/effects")
def effects(days: int = Query(180, ge=7, le=3650), db: Session = Depends(get_db)):
    return journal.effects(db, days)


@router.put("/{day}", responses={400: {"description": "The day is in the future"}})
def save(day: date, body: EntryIn, db: Session = Depends(get_db)):
    # One day of slack: the browser can be a time zone ahead of the server.
    if day > clock.today() + timedelta(days=1):
        raise HTTPException(400, tr("journal.past_only"))
    entry = db.get(JournalEntry, day) or JournalEntry(day=day)
    entry.tags = [t for t in journal.TAGS if t in body.tags]
    entry.note = body.note.strip()
    db.add(entry)
    db.commit()
    return row(entry)


@router.delete("/{day}")
def delete(day: date, db: Session = Depends(get_db)):
    entry = db.get(JournalEntry, day)
    if not entry:
        raise HTTPException(404)
    db.delete(entry)
    db.commit()
    return {"ok": True}
