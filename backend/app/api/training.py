"""Training load, personal records and dated goals."""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app import clock
from app.auth import get_db, require_user
from app.i18n import tr
from app.insights import training
from app.models import Goal

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])


@router.get("/training/load")
def load(days: int = Query(90, ge=7, le=training.MAX_DAYS), db: Session = Depends(get_db)):
    return training.load(db, days)


@router.get("/training/records")
def records(db: Session = Depends(get_db)):
    return training.records(db)


class GoalIn(BaseModel):
    kind: Literal["run_time", "run_distance"]
    distance_m: float = Field(ge=100, le=500_000, allow_inf_nan=False)
    target_s: float | None = Field(None, ge=60, le=86_400, allow_inf_nan=False)
    deadline: date

    @model_validator(mode="after")
    def check(self):
        if self.kind == "run_time":
            if self.distance_m not in training.RECORD_DISTANCES:
                raise ValueError("A time goal must be for 1, 5 or 10 km")
            if self.target_s is None:
                raise ValueError("A time goal needs a target time")
        return self


@router.get("/goals")
def list_goals(db: Session = Depends(get_db)):
    return training.goals(db)


@router.post("/goals", responses={400: {"description": "The deadline is in the past or more than ten years ahead"}})
def add_goal(body: GoalIn, db: Session = Depends(get_db)):
    today = clock.today()
    if not today <= body.deadline <= today + timedelta(days=3650):
        raise HTTPException(400, tr("training.deadline"))
    goal = Goal(kind=body.kind, distance_m=body.distance_m, target_s=body.target_s if body.kind == "run_time" else None, start_day=today, deadline=body.deadline)
    db.add(goal)
    db.commit()
    return {"id": goal.id}


@router.delete("/goals/{goal_id}")
def delete_goal(goal_id: int, db: Session = Depends(get_db)):
    goal = db.get(Goal, goal_id)
    if not goal:
        raise HTTPException(404)
    db.delete(goal)
    db.commit()
    return {"ok": True}
