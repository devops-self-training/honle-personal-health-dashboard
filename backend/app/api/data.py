"""Dashboard and measurement endpoints."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import clock, user_settings
from app.api.common import activity_dict, date_range, row
from app.auth import get_db, require_user
from app.i18n import tr
from app.ingest.normalize import local_day, utc_now
from app.insights import sleep as sleep_insights
from app.models import Activity, BodyComp, DailySummary, HrHourly, Hrv, Sleep, UserMetrics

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

    week_intensity = db.query(func.sum(DailySummary.intensity_minutes)).filter(DailySummary.day > clock.today() - timedelta(days=7)).scalar()
    last_run = (
        db.query(Activity)
        .filter(Activity.activity_type.contains("run"), Activity.distance_m.isnot(None))
        .order_by(Activity.start_time.desc())
        .first()
    )
    prefs = user_settings.get_all(db)

    start = clock.today() - timedelta(days=days)
    trend: dict[date, dict] = {}

    def put(day, **values):
        trend.setdefault(day, {"day": day}).update(values)

    for d in db.query(DailySummary).filter(DailySummary.day >= start):
        put(d.day, steps=d.steps, resting_hr=d.resting_hr, stress_avg=d.stress_avg, body_battery_high=d.body_battery_high, intensity_min=d.intensity_minutes)
    for s in db.query(Sleep).filter(Sleep.day >= start):
        put(s.day, sleep_h=s.duration_s / 3600 if s.duration_s else None, sleep_score=s.score)
    for h in db.query(Hrv).filter(Hrv.day >= start):
        put(h.day, hrv=h.last_night_avg)
    for m in db.query(UserMetrics).filter(UserMetrics.day >= start, UserMetrics.vo2max.isnot(None)):
        put(m.day, vo2max=m.vo2max)
    # A day early: the start time is UTC, and the day counted is the local one.
    distance: dict[date, float] = {}
    since = datetime.combine(start - timedelta(days=1), datetime.min.time())
    for a in db.query(Activity).filter(Activity.start_time >= since, Activity.distance_m > 0):
        day = local_day(a.start_time, a.tz_offset_s or 0)
        if day >= start:
            distance[day] = distance.get(day, 0) + a.distance_m / 1000
    for day, km in distance.items():
        put(day, distance_km=km)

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
    return [_sleep_row(s) for s in rows]


def _sleep_row(s: Sleep) -> dict:
    """One night without its stage timeline, which only the night detail sends."""
    offset = timedelta(seconds=s.tz_offset_s or 0)
    out = row(
        s,
        start_local=s.start_time + offset if s.start_time else None,
        end_local=s.end_time + offset if s.end_time else None,
        has_stages=bool(s.stages),
    )
    out.pop("stages", None)
    return out


BASELINE_NIGHTS = 14


@router.get("/sleep/night/{day}", responses={404: {"description": "No sleep recorded for this night"}})
def sleep_night(day: date, db: Session = Depends(get_db)):
    """One night in detail: stage timeline, overnight heart rate, HRV, and the usual values of the nights before."""
    s = db.get(Sleep, day)
    if s is None:
        raise HTTPException(404, tr("data.no_sleep"))
    offset = timedelta(seconds=s.tz_offset_s or 0)
    epoch = datetime(1970, 1, 1)

    def local(ts: int) -> datetime:
        return epoch + timedelta(seconds=ts) + offset

    stages = [{"start": local(a), "end": local(b), "stage": stage} for a, b, stage in s.stages or []]

    hr = []
    if s.start_time and s.end_time:
        first = (s.start_time + offset).replace(minute=0, second=0, microsecond=0)
        hours = db.query(HrHourly).filter(HrHourly.hour_local.between(first, s.end_time + offset)).order_by(HrHourly.hour_local)
        hr = [{"hour": h.hour_local, "bpm": round(h.hr_sum / h.hr_count, 1)} for h in hours if h.hr_count]

    hrv = db.get(Hrv, day)
    daily = db.get(DailySummary, day)

    before = db.query(Sleep).filter(Sleep.day < day).order_by(Sleep.day.desc()).limit(BASELINE_NIGHTS).all()
    hrv_before = db.query(Hrv).filter(Hrv.day < day, Hrv.day >= day - timedelta(days=BASELINE_NIGHTS)).all()
    rhr_before = db.query(DailySummary).filter(DailySummary.day < day, DailySummary.day >= day - timedelta(days=BASELINE_NIGHTS)).all()

    def mean(values) -> float | None:
        values = [v for v in values if v is not None]
        return round(sum(values) / len(values), 1) if values else None

    newer = db.query(func.min(Sleep.day)).filter(Sleep.day > day).scalar()
    older = db.query(func.max(Sleep.day)).filter(Sleep.day < day).scalar()
    return {
        "night": _sleep_row(s),
        "stages": stages,
        "hr": hr,
        "hrv": {"last_night_avg": hrv.last_night_avg, "last_night_5min_high": hrv.last_night_5min_high, "status": hrv.status} if hrv else None,
        "resting_hr": daily.resting_hr if daily else None,
        "usual": {
            "nights": len(before),
            "duration_s": mean(b.duration_s for b in before),
            "deep_s": mean(b.deep_s for b in before),
            "light_s": mean(b.light_s for b in before),
            "rem_s": mean(b.rem_s for b in before),
            "awake_s": mean(b.awake_s for b in before),
            "score": mean(b.score for b in before),
            "hrv": mean(h.last_night_avg for h in hrv_before),
            "resting_hr": mean(d.resting_hr for d in rhr_before),
        },
        "older": older,
        "newer": newer,
    }


@router.get("/sleep/insights")
def sleep_recommendations(db: Session = Depends(get_db)):
    since = clock.today() - timedelta(days=60)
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
