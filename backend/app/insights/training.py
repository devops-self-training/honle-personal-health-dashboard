"""Training load, best running efforts and progress on dated goals."""

import math
import threading
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import clock, user_settings
from app.ingest.normalize import local_day
from app.models import Activity, ActivitySample, BestEffort, DailySummary, Goal

WEEK = 7
USUAL = 28
# Longest trend load() computes, so a caller cannot make it loop without end.
MAX_DAYS = 730
RECORD_DISTANCES = (1000, 5000, 10000)
RECORDS_SHOWN = 3
# Faster than any runner: a GPS jump, not movement.
MAX_RUN_SPEED_MPS = 11.0
# If the track length differs more than this from Garmin's distance, its split times cannot be trusted.
MAX_DISTANCE_ERROR = 0.1

# Two requests that arrive together must not fill the cache twice.
_efforts_lock = threading.Lock()


# --- training load ---


def activity_load(duration_s: float, avg_hr: float, max_hr: float, resting_hr: float) -> float:
    """Banister TRIMP: minutes weighted by how close the average heart rate is to the maximum."""
    if max_hr <= resting_hr:
        return 0.0
    reserve = min(max((avg_hr - resting_hr) / (max_hr - resting_hr), 0.0), 1.0)
    return duration_s / 60 * reserve * 0.64 * math.exp(1.92 * reserve)


def _status(ratio: float) -> str:
    if ratio < 0.8:
        return "low"
    if ratio <= 1.3:
        return "steady"
    return "rising" if ratio <= 1.5 else "high"


def _activity_day(a: Activity | None) -> date | None:
    return local_day(a.start_time, a.tz_offset_s or 0) if a else None


def _load_per_day(db: Session, since: datetime, as_of: date) -> tuple[dict[date, float], int]:
    """Summed load per local day, and how many activities of the last 28 days have no heart rate."""
    settings = user_settings.get_all(db)
    per_day: dict[date, float] = defaultdict(float)
    without_hr = 0
    for a in db.query(Activity).filter(Activity.start_time >= since):
        day = _activity_day(a)
        if a.avg_hr and a.duration_s:
            per_day[day] += activity_load(a.duration_s, a.avg_hr, settings["max_hr"], settings["resting_hr"])
        elif as_of - timedelta(days=USUAL) < day <= as_of:
            without_hr += 1
    return per_day, without_hr


def load(db: Session, days: int = 90) -> dict:
    """Load of the last 7 days against the usual week (average of the last 28 days), per day.

    It counts up to the last day with data, so days that are not synced yet do not look like rest.
    """
    days = max(1, min(int(days), MAX_DAYS))
    last_daily = db.query(func.max(DailySummary.day)).scalar()
    newest = db.query(Activity).order_by(Activity.start_time.desc()).first()
    oldest = db.query(Activity).order_by(Activity.start_time).first()
    known = [d for d in (last_daily, _activity_day(newest)) if d]
    as_of = min(max(known), clock.today()) if known else clock.today()
    first_day = _activity_day(oldest)

    start = as_of - timedelta(days=days - 1)
    since = datetime.combine(start - timedelta(days=USUAL + 1), datetime.min.time())
    per_day, without_hr = _load_per_day(db, since, as_of)

    def total(end: date, n: int) -> float:
        return sum(per_day.get(end - timedelta(days=i), 0.0) for i in range(n))

    trend = []
    for i in range(days):
        day = start + timedelta(days=i)
        # Before 28 days of history the "usual week" would be too low and every week would look hard.
        enough = first_day is not None and day - timedelta(days=USUAL - 1) >= first_day
        trend.append({"day": day, "week": round(total(day, WEEK)), "usual_week": round(total(day, USUAL) / (USUAL / WEEK)) if enough else None})

    week, usual = total(as_of, WEEK), total(as_of, USUAL) / (USUAL / WEEK)
    ratio = week / usual if trend[-1]["usual_week"] else None
    return {
        "as_of": as_of,
        "week": round(week),
        "usual_week": trend[-1]["usual_week"],
        "ratio": round(ratio, 2) if ratio is not None else None,
        "status": _status(ratio) if ratio is not None else None,
        "activities_without_hr": without_hr,
        "trend": trend,
    }


def current(data: dict) -> dict:
    """The latest values without the daily series, JSON-safe, for Claude."""
    return {**{k: data[k] for k in ("week", "usual_week", "ratio", "status")}, "as_of": data["as_of"].isoformat()}


# --- best efforts ---


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(h))


def _step(prev, cur, dt: float) -> float:
    """Metres between two rows. An impossible GPS jump falls back to the recorded speed."""
    if None not in (prev[1], prev[2], cur[1], cur[2]):
        step = _haversine_m(prev[1], prev[2], cur[1], cur[2])
        if step / dt <= MAX_RUN_SPEED_MPS:
            return step
    return min(cur[3] or 0.0, MAX_RUN_SPEED_MPS) * dt


def track(samples, distance_m: float | None) -> tuple[list[float], list[float]] | None:
    """Elapsed seconds and metres covered at each sample, scaled to Garmin's own distance.

    `samples` are (ts, lat, lon, speed_mps) rows in time order. None if the track does not match the distance.
    """
    times, metres = [], []
    prev = None
    for cur in samples:
        if prev is None:
            times.append(0.0)
            metres.append(0.0)
            prev = cur
            continue
        dt = (cur[0] - prev[0]).total_seconds()
        if dt <= 0:
            continue
        times.append(times[-1] + dt)
        metres.append(metres[-1] + _step(prev, cur, dt))
        prev = cur
    if not metres or metres[-1] <= 0:
        return None
    if distance_m:
        scale = distance_m / metres[-1]
        if abs(scale - 1) > MAX_DISTANCE_ERROR:
            return None
        metres = [m * scale for m in metres]
    return times, metres


def fastest(times: list[float], metres: list[float], distance: float) -> float | None:
    """Shortest elapsed time over any stretch of `distance` metres. Pauses count."""
    best, i = None, 0
    for j in range(1, len(metres)):
        begin = metres[j] - distance
        if begin < -0.5:  # Half a metre of rounding, so an exact 5.00 km run counts.
            continue
        begin = max(begin, 0.0)
        while i + 1 < j and metres[i + 1] <= begin:
            i += 1
        gap = metres[i + 1] - metres[i]
        started = times[i] + ((begin - metres[i]) / gap * (times[i + 1] - times[i]) if gap > 0 else 0.0)
        seconds = times[j] - started
        if best is None or seconds < best:
            best = seconds
    return best


def _is_run():
    return Activity.activity_type.contains("run")


def update_efforts(db: Session) -> None:
    """Fill the cache for runs that are not in it yet. Slow only the first time."""
    with _efforts_lock:
        cached = db.query(BestEffort.activity_id).distinct()
        for activity_id, distance_m in db.query(Activity.id, Activity.distance_m).filter(_is_run(), Activity.id.notin_(cached)).all():
            rows = (
                db.query(ActivitySample.ts, ActivitySample.lat, ActivitySample.lon, ActivitySample.speed_mps)
                .filter(ActivitySample.activity_id == activity_id)
                .order_by(ActivitySample.ts)
            )
            t = track(rows, distance_m)
            db.add_all(BestEffort(activity_id=activity_id, distance_m=d, seconds=fastest(*t, d) if t else None) for d in RECORD_DISTANCES)
            db.commit()


def records(db: Session) -> list[dict]:
    """The fastest runs over each record distance, best first. A run counts once per distance."""
    update_efforts(db)
    out = []
    for distance in RECORD_DISTANCES:
        rows = (
            db.query(BestEffort.seconds, Activity)
            .join(Activity, Activity.id == BestEffort.activity_id)
            .filter(BestEffort.distance_m == distance, BestEffort.seconds.isnot(None))
            .order_by(BestEffort.seconds)
            .limit(RECORDS_SHOWN)
        )
        out.append(
            {
                "distance_m": distance,
                "efforts": [
                    {"seconds": round(s, 1), "activity_id": a.id, "name": a.name, "activity_type": a.activity_type, "day": local_day(a.start_time, a.tz_offset_s or 0)}
                    for s, a in rows
                ],
            }
        )
    return out


# --- goals ---


def goals(db: Session, today: date | None = None) -> list[dict]:
    """Every goal with the best result between its start day and deadline. Open goals first, soonest deadline first."""
    items = db.query(Goal).all()
    if any(g.kind == "run_time" for g in items):
        update_efforts(db)
    out = [_progress(db, g, today or clock.today()) for g in items]
    order = {"active": 0, "achieved": 1, "missed": 2}
    return sorted(out, key=lambda g: (order[g["status"]], g["deadline"]))


def _progress(db: Session, g: Goal, today: date) -> dict:
    # Start times are UTC; read a day either side and compare local days.
    lo = datetime.combine(g.start_day - timedelta(days=1), datetime.min.time())
    hi = datetime.combine(g.deadline + timedelta(days=2), datetime.min.time())
    if g.kind == "run_time":
        q = db.query(BestEffort.seconds, Activity).join(Activity, Activity.id == BestEffort.activity_id)
        q = q.filter(BestEffort.distance_m == int(g.distance_m), BestEffort.seconds.isnot(None))
        pick = min
    else:
        q = db.query(Activity.distance_m, Activity).filter(_is_run(), Activity.distance_m.isnot(None))
        pick = max
    results = [
        (value, a.id)
        for value, a in q.filter(Activity.start_time >= lo, Activity.start_time < hi)
        if g.start_day <= local_day(a.start_time, a.tz_offset_s or 0) <= g.deadline
    ]
    best, activity_id = pick(results) if results else (None, None)
    met = best is not None and (best <= g.target_s if g.kind == "run_time" else best >= g.distance_m)
    return {
        "id": g.id,
        "kind": g.kind,
        "distance_m": g.distance_m,
        "target_s": g.target_s,
        "start_day": g.start_day,
        "deadline": g.deadline,
        "days_left": max((g.deadline - today).days, 0),
        "status": "achieved" if met else "missed" if today > g.deadline else "active",
        "best": best,
        "best_activity_id": activity_id,
    }
