"""Help reviewing data in claude.ai: copyable prompts and the connector URL."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import claude_data, workers_ai
from app.auth import require_user
from app.config import get_settings
from app.api.common import row
from app.db import get_db
from app.models import ActivityReview, HealthReview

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
def connector():
    s = get_settings()
    if not s.mcp_secret:
        return {"enabled": False, "url": None}
    return {"enabled": True, "url": f"{s.public_base_url.rstrip('/')}/mcp/{s.mcp_secret}/"}


@router.get("/ai")
def ai_status():
    on = workers_ai.enabled()
    return {"enabled": on, "model": get_settings().cf_ai_model if on else None}


def _ai(prompt: str) -> str:
    try:
        return workers_ai.chat(prompt)
    except workers_ai.WorkersAIError as exc:
        raise HTTPException(502, str(exc)) from None


@router.post("/activity/{activity_id}/ai-review")
def ai_activity_review(activity_id: int, db: Session = Depends(get_db)):
    """Ask Workers AI to review one workout and save the answer as a review."""
    prompt = claude_data.activity_prompt(db, activity_id)
    if prompt is None:
        raise HTTPException(404)
    text = _ai(prompt + claude_data.AI_ACTIVITY_FORMAT)[: claude_data.MAX_REVIEW_CHARS]
    return row(claude_data.save_review(db, activity_id, text, "workers_ai"))


ReviewKind = Literal["health", "sleep"]


@router.post("/overview/ai-review")
def ai_overview_review(days: int = Query(30, ge=7, le=365), kind: ReviewKind = "health", db: Session = Depends(get_db)):
    """Ask Workers AI to review health, sleep and training for the period, and save the answer."""
    text = _ai(claude_data.overview_prompt(db, days) + claude_data.AI_OVERVIEW_FORMAT)[: claude_data.MAX_REVIEW_CHARS]
    review = HealthReview(kind=kind, days=days, model=get_settings().cf_ai_model, source="workers_ai", text=text)
    db.add(review)
    db.commit()
    return row(review)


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
