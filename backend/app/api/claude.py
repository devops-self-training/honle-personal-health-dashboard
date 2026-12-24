"""Help reviewing data in claude.ai: copyable prompts and the connector URL."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import ai_memory, claude_data, users, workers_ai
from app.api.common import row
from app.auth import get_db, require_user
from app.config import get_settings
from app.db import system_session
from app.models import ActivityReview, HealthReview, User

router = APIRouter(prefix="/api/claude", dependencies=[Depends(require_user)])


@router.get("/activity/{activity_id}")
def activity_prompt(activity_id: int, db: Session = Depends(get_db)):
    text = claude_data.activity_prompt(db, activity_id)
    if text is None:
        raise HTTPException(404)
    return {"text": text}


@router.get("/overview")
def overview_prompt(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db)):
    return {"text": claude_data.overview_prompt(db, days)}


@router.get("/connector")
def connector(user: User = Depends(require_user)):
    return {"enabled": user.mcp_token_hash is not None}


@router.post("/connector")
def create_connector(user: User = Depends(require_user)):
    """A new connector URL. It is shown only once, and the previous one stops working."""
    with system_session() as db:
        token = users.new_mcp_token(db, user.id)
    return {"enabled": True, "url": f"{get_settings().public_base_url.rstrip('/')}/mcp/{token}/"}


@router.delete("/connector")
def delete_connector(user: User = Depends(require_user)):
    with system_session() as db:
        db.get(User, user.id).mcp_token_hash = None
        db.commit()
    return {"enabled": False}


@router.get("/ai")
def ai_status(user: User = Depends(require_user)):
    """`available`: set up on the server. `enabled`: also turned on by this user."""
    available = workers_ai.enabled()
    return {"available": available, "enabled": available and user.ai_reviews_enabled, "model": get_settings().cf_ai_model if available else None}


def _ai(prompt: str) -> str:
    try:
        return workers_ai.chat(prompt)
    except workers_ai.WorkersAIError as exc:
        raise HTTPException(502, str(exc)) from None


def require_ai_consent(user: User = Depends(require_user)) -> None:
    if not user.ai_reviews_enabled:
        raise HTTPException(403, "Turn on AI reviews in Settings first. They send your health data to Cloudflare.")


@router.post("/activity/{activity_id}/ai-review", dependencies=[Depends(require_ai_consent)])
def ai_activity_review(activity_id: int, db: Session = Depends(get_db)):
    """Ask Workers AI to review one workout and save the answer as a review."""
    prompt = claude_data.activity_prompt(db, activity_id)
    if prompt is None:
        raise HTTPException(404)
    text = _ai(prompt + claude_data.AI_ACTIVITY_FORMAT)[: claude_data.MAX_REVIEW_CHARS]
    return row(claude_data.save_review(db, activity_id, text, "workers_ai"))


ReviewKind = Literal["health", "sleep"]


@router.post("/overview/ai-review", dependencies=[Depends(require_ai_consent)])
def ai_overview_review(days: int = Query(30, ge=7, le=365), kind: ReviewKind = "health", db: Session = Depends(get_db)):
    """Ask Workers AI to review health, sleep and training for the period, and save the answer.

    The prompt includes the memory profile and the previous review of this kind; the model's
    updated memory is stored and kept out of the review text.
    """
    prompt = claude_data.overview_prompt(db, days) + ai_memory.context(db, kind) + claude_data.AI_OVERVIEW_FORMAT + ai_memory.MEMORY_FORMAT
    text, memory = ai_memory.split(_ai(prompt))
    if not text:
        raise HTTPException(502, "Workers AI returned only a memory update and no review; try again")
    review = HealthReview(kind=kind, days=days, model=get_settings().cf_ai_model, source="workers_ai", text=text[: claude_data.MAX_REVIEW_CHARS])
    db.add(review)
    db.commit()
    if memory:
        ai_memory.update(db, kind, memory=memory)
    return row(review)


class MemoryIn(BaseModel):
    notes: str | None = Field(None, max_length=ai_memory.MAX_NOTES_CHARS)
    memory: str | None = Field(None, max_length=ai_memory.MAX_MEMORY_CHARS)


@router.get("/memory")
def get_memory(kind: ReviewKind = "health", db: Session = Depends(get_db)):
    """The memory profile the next health or sleep review starts from."""
    m = ai_memory.get(db, kind)
    return {"kind": kind, "notes": m.notes or "", "memory": m.memory or "", "updated_at": m.updated_at}


@router.put("/memory")
def put_memory(body: MemoryIn, kind: ReviewKind = "health", db: Session = Depends(get_db)):
    """Edit the user's notes and/or the model's memory; fields left out are kept."""
    ai_memory.update(db, kind, notes=body.notes, memory=body.memory)
    return get_memory(kind, db)


@router.delete("/memory")
def delete_memory(kind: ReviewKind = "health", db: Session = Depends(get_db)):
    """Forget the notes and memory for this kind. Saved reviews are kept."""
    ai_memory.reset(db, kind)
    return {"ok": True}


@router.get("/overview/reviews")
def list_health_reviews(kind: ReviewKind = "health", limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    """Saved health or sleep reviews, newest first."""
    rows = db.query(HealthReview).filter(HealthReview.kind == kind).order_by(HealthReview.id.desc()).limit(limit)
    return [row(r) for r in rows]


@router.delete("/overview/reviews/{review_id}")
def delete_health_review(review_id: int, db: Session = Depends(get_db)):
    review = db.get(HealthReview, review_id)
    if not review:
        raise HTTPException(404)
    db.delete(review)
    db.commit()
    return {"ok": True}


class ReviewIn(BaseModel):
    text: str = Field(min_length=1, max_length=claude_data.MAX_REVIEW_CHARS)


@router.get("/activity/{activity_id}/reviews")
def list_reviews(activity_id: int, db: Session = Depends(get_db)):
    rows = db.query(ActivityReview).filter(ActivityReview.activity_id == activity_id).order_by(ActivityReview.id.desc())
    return [row(r) for r in rows]


@router.post("/activity/{activity_id}/reviews")
def add_review(activity_id: int, body: ReviewIn, db: Session = Depends(get_db)):
    try:
        return row(claude_data.save_review(db, activity_id, body.text, "pasted"))
    except LookupError:
        raise HTTPException(404) from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.delete("/reviews/{review_id}")
def delete_review(review_id: int, db: Session = Depends(get_db)):
    review = db.get(ActivityReview, review_id)
    if not review:
        raise HTTPException(404)
    db.delete(review)
    db.commit()
    return {"ok": True}
