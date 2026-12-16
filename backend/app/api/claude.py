"""Help reviewing data in claude.ai: copyable prompts and the connector URL."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import claude_data
from app.auth import require_user
from app.config import get_settings
from app.api.common import row
from app.db import get_db
from app.models import ActivityReview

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
