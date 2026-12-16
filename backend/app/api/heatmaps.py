"""Heatmap endpoints: calendar, heart rate by weekday/hour, GPS routes."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.common import date_range
from app.auth import require_user
from app.db import get_db
from app.models import Activity, ActivitySample, DailySummary, HrHourly, Sleep

router = APIRouter(prefix="/api/heatmap", dependencies=[Depends(require_user)])

DAILY_METRICS = {"steps": DailySummary.steps, "resting_hr": DailySummary.resting_hr, "stress": DailySummary.stress_avg}
MAX_ROUTE_CELLS = 250_000


@router.get("/calendar")
def calendar(metric: str = "distance", year: int | None = None, db: Session = Depends(get_db)):
    year = year or date.today().year
    start, end = date(year, 1, 1), date(year, 12, 31)
    values: dict[date, float] = defaultdict(float)

    if metric in ("distance", "duration", "count"):
        # Local day of each activity; scan a day either side for time-zone shifts.
        lo = datetime.combine(start - timedelta(days=1), datetime.min.time())
        hi = datetime.combine(end + timedelta(days=2), datetime.min.time())
        for a in db.query(Activity).filter(Activity.start_time.between(lo, hi)):
            day = (a.start_time + timedelta(seconds=a.tz_offset_s or 0)).date()
            if start <= day <= end:
                if metric == "distance":
                    values[day] += (a.distance_m or 0) / 1000
                elif metric == "duration":
                    values[day] += (a.duration_s or 0) / 3600
                else:
                    values[day] += 1
    elif metric in DAILY_METRICS:
        col = DAILY_METRICS[metric]
        for day, v in db.query(DailySummary.day, col).filter(DailySummary.day.between(start, end), col.isnot(None)):
            values[day] = float(v)
    elif metric in ("sleep_score", "sleep_hours"):
        for s in db.query(Sleep).filter(Sleep.day.between(start, end)):
            v = s.score if metric == "sleep_score" else (s.duration_s / 3600 if s.duration_s else None)
            if v is not None:
                values[s.day] = float(v)
    else:
        raise HTTPException(400, f"unknown metric {metric}")

    years = sorted({y for (y,) in db.query(func.extract("year", DailySummary.day)).distinct()} | {year})
    return {"year": year, "metric": metric, "data": [[d.isoformat(), round(v, 2)] for d, v in sorted(values.items())], "years": [int(y) for y in years]}


@router.get("/hr")
def hr_week_hour(from_: date | None = Query(None, alias="from"), to: date | None = None, db: Session = Depends(get_db)):
    """Average all-day heart rate in a weekday (0=Mon) x hour-of-day grid."""
    from_, to = date_range(from_, to)
    lo, hi = datetime.combine(from_, datetime.min.time()), datetime.combine(to + timedelta(days=1), datetime.min.time())
    sums = defaultdict(float)
    counts = defaultdict(int)
    for r in db.query(HrHourly).filter(HrHourly.hour_local >= lo, HrHourly.hour_local < hi):
        key = (r.hour_local.weekday(), r.hour_local.hour)
        sums[key] += r.hr_sum
        counts[key] += r.hr_count
    cells = [[hour, wd, round(sums[(wd, hour)] / counts[(wd, hour)], 1)] for (wd, hour) in counts if counts[(wd, hour)]]
    return {"from": from_, "to": to, "cells": cells}


@router.get("/routes")
def routes(
    type: str | None = None,
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    grid: float = Query(0.0003, ge=0.00005, le=0.05, description="cell size in degrees (~30 m default)"),
    db: Session = Depends(get_db),
):
    """GPS points snapped to a grid and counted, so all history stays a bounded payload."""
    gx = func.round(ActivitySample.lon / grid).label("gx")
    gy = func.round(ActivitySample.lat / grid).label("gy")
    q = (
        db.query(gx, gy, func.count().label("n"))
        .join(Activity, Activity.id == ActivitySample.activity_id)
        .filter(ActivitySample.lat.isnot(None), ActivitySample.lon.isnot(None))
    )
    if type:
        q = q.filter(Activity.activity_type == type)
    if from_:
        q = q.filter(Activity.start_time >= datetime.combine(from_, datetime.min.time()))
    if to:
        q = q.filter(Activity.start_time < datetime.combine(to + timedelta(days=1), datetime.min.time()))
    rows = q.group_by(gx, gy).limit(MAX_ROUTE_CELLS).all()
    points = [[round(x * grid, 6), round(y * grid, 6), n] for x, y, n in rows]
    types = [t for (t,) in db.query(Activity.activity_type).distinct().order_by(Activity.activity_type)]
    return {"grid": grid, "points": points, "truncated": len(rows) >= MAX_ROUTE_CELLS, "types": types}
