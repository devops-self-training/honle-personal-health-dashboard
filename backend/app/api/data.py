"""Dashboard and measurement endpoints."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import user_settings
from app.api.common import activity_dict, date_range, row
from app.auth import get_db, require_user
from app.ingest.normalize import utc_now
from app.insights import sleep as sleep_insights
from app.models import Activity, BodyComp, DailySummary, Hrv, Sleep, UserMetrics

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])

MAX_DETAIL_SAMPLES = 2000
MAX_SAMPLE_GAP_S = 30


def _latest(db: Session, model, attr: str, order_col):
    col = getattr(model, attr)
    obj = db.query(model).filter(col.isnot(None)).order_by(order_col.desc()).first()
    return (getattr(obj, attr), getattr(obj, order_col.key)) if obj else (None, None)


@router.get("/dashboard")
def dashboard(days: int = Query(30, ge=7, le=730), db: Session = Depends(get_db)):
    def tile(model, attr, order_col):
        value, when = _latest(db, model, attr, order_col)
        return {"value": value, "date": when}

    week_ago = utc_now() - timedelta(days=7)
    week = db.query(func.coalesce(func.sum(Activity.distance_m), 0), func.count(Activity.id)).filter(Activity.start_time >= week_ago).one()

    week_intensity = db.query(func.sum(DailySummary.intensity_minutes)).filter(DailySummary.day > date.today() - timedelta(days=7)).scalar()
    last_run = (
        db.query(Activity)
        .filter(Activity.activity_type.contains("run"), Activity.distance_m.isnot(None))
        .order_by(Activity.start_time.desc())
        .first()
    )
    prefs = user_settings.get_all(db)

    start = date.today() - timedelta(days=days)
    trend: dict[date, dict] = {}

    def put(day, **values):
        trend.setdefault(day, {"day": day}).update(values)

    for d in db.query(DailySummary).filter(DailySummary.day >= start):
        put(d.day, steps=d.steps, resting_hr=d.resting_hr, stress_avg=d.stress_avg, body_battery_high=d.body_battery_high)
    for s in db.query(Sleep).filter(Sleep.day >= start):
        put(s.day, sleep_h=s.duration_s / 3600 if s.duration_s else None, sleep_score=s.score)
    for h in db.query(Hrv).filter(Hrv.day >= start):
        put(h.day, hrv=h.last_night_avg)

    return {
        "tiles": {
            "steps": tile(DailySummary, "steps", DailySummary.day),
            "resting_hr": tile(DailySummary, "resting_hr", DailySummary.day),
            "body_battery": tile(DailySummary, "body_battery_high", DailySummary.day),
            "stress": tile(DailySummary, "stress_avg", DailySummary.day),
            "sleep_score": tile(Sleep, "score", Sleep.day),
            "sleep_s": tile(Sleep, "duration_s", Sleep.day),
            "hrv": tile(Hrv, "last_night_avg", Hrv.day),
            "hrv_status": tile(Hrv, "status", Hrv.day),
            "vo2max": tile(UserMetrics, "vo2max", UserMetrics.day),
            "weight_kg": tile(BodyComp, "weight_kg", BodyComp.measured_at),
            "week_distance_m": {"value": float(week[0]), "count": week[1]},
            "week_intensity_min": {"value": week_intensity},
            "last_run_m": {
                "value": last_run.distance_m if last_run else None,
                "date": (last_run.start_time + timedelta(seconds=last_run.tz_offset_s or 0)).date() if last_run else None,
            },
        },
        "goals": {
            "steps": prefs["steps_goal"],
            "week_intensity_min": prefs["week_intensity_goal_min"],
            "run_km": prefs["run_goal_km"],
            "week_km": prefs["week_goal_km"],
            "sleep_h": prefs["sleep_target_h"],
        },
        "trend": sorted(trend.values(), key=lambda r: r["day"]),
        "recent": [activity_dict(a) for a in db.query(Activity).order_by(Activity.start_time.desc()).limit(6)],
    }


@router.get("/activities")
def activities(
    type: str | None = None,
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    limit: int = Query(50, le=500),
    offset: int = 0,
    db: Session = Depends(get_db),
):
    q = db.query(Activity)
    if type:
        q = q.filter(Activity.activity_type == type)
    if from_:
        q = q.filter(Activity.start_time >= datetime.combine(from_, datetime.min.time()))
    if to:
        q = q.filter(Activity.start_time < datetime.combine(to + timedelta(days=1), datetime.min.time()))
    total = q.count()
    items = q.order_by(Activity.start_time.desc()).offset(offset).limit(limit).all()
    types = [t for (t,) in db.query(Activity.activity_type).distinct().order_by(Activity.activity_type)]
    return {"total": total, "items": [activity_dict(a) for a in items], "types": types}


@router.get("/activities/{activity_id}")
def activity_detail(activity_id: int, db: Session = Depends(get_db)):
    a = db.get(Activity, activity_id)
    if not a:
        raise HTTPException(404)
    samples = a.samples
    stride = max(1, len(samples) // MAX_DETAIL_SAMPLES)

    max_hr = user_settings.get_all(db)["max_hr"]
    zones = user_settings.hr_zones(max_hr)
    zone_s = [0.0] * len(zones)
    for prev, cur in zip(samples, samples[1:]):
        if cur.hr is None:
            continue
        dt = min((cur.ts - prev.ts).total_seconds(), MAX_SAMPLE_GAP_S)
        for i, (_, lo, hi) in enumerate(zones):
            if lo <= cur.hr < hi:
                zone_s[i] += dt
                break

    return {
        **activity_dict(a),
        "samples": [
            {"t": (s.ts - a.start_time).total_seconds(), "lat": s.lat, "lon": s.lon, "hr": s.hr, "speed": s.speed_mps, "alt": s.altitude_m, "cad": s.cadence}
            for s in samples[::stride]
        ],
        "zones": [{"zone": z, "from_bpm": round(lo), "to_bpm": round(hi), "seconds": round(sec)} for (z, lo, hi), sec in zip(zones, zone_s)],
    }


@router.get("/health/daily")
def health_daily(from_: date | None = Query(None, alias="from"), to: date | None = None, db: Session = Depends(get_db)):
    from_, to = date_range(from_, to)
    rows = db.query(DailySummary).filter(DailySummary.day.between(from_, to)).order_by(DailySummary.day)
    return [row(r) for r in rows]


@router.get("/sleep")
def sleep_list(from_: date | None = Query(None, alias="from"), to: date | None = None, db: Session = Depends(get_db)):
    from_, to = date_range(from_, to)
    rows = db.query(Sleep).filter(Sleep.day.between(from_, to)).order_by(Sleep.day)
    out = []
    for s in rows:
        offset = timedelta(seconds=s.tz_offset_s or 0)
        out.append(
            row(
                s,
                start_local=s.start_time + offset if s.start_time else None,
                end_local=s.end_time + offset if s.end_time else None,
            )
        )
    return out


@router.get("/sleep/insights")
def sleep_recommendations(db: Session = Depends(get_db)):
    since = date.today() - timedelta(days=60)
    sleeps = db.query(Sleep).filter(Sleep.day >= since).order_by(Sleep.day).all()
    daily = db.query(DailySummary).filter(DailySummary.day >= since).all()
    hrv = db.query(Hrv).filter(Hrv.day >= since).all()
    acts = db.query(Activity).filter(Activity.start_time >= datetime.combine(since, datetime.min.time())).all()
    return sleep_insights.build(sleeps, daily, hrv, acts, user_settings.get_all(db))


@router.get("/body")
def body(from_: date | None = Query(None, alias="from"), to: date | None = None, db: Session = Depends(get_db)):
    from_, to = date_range(from_, to, default_days=365)
    start, end = datetime.combine(from_, datetime.min.time()), datetime.combine(to + timedelta(days=1), datetime.min.time())
    return {
        "body_comp": [row(r) for r in db.query(BodyComp).filter(BodyComp.measured_at.between(start, end)).order_by(BodyComp.measured_at)],
        "hrv": [row(r) for r in db.query(Hrv).filter(Hrv.day.between(from_, to)).order_by(Hrv.day)],
        "metrics": [row(r) for r in db.query(UserMetrics).filter(UserMetrics.day.between(from_, to)).order_by(UserMetrics.day)],
    }
