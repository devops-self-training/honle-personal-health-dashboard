"""Single place that writes Garmin data into the database.

Both ingest paths (official API webhooks and FIT/export uploads) convert their
input into the plain-dict shapes below and call these functions. Upserts only
overwrite fields that are not None, so partial records from different sources
merge instead of erasing each other.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models import Activity, ActivitySample, BestEffort, BodyComp, DailySummary, HrHourly, Hrv, Sleep, UserMetrics


def utc_now() -> datetime:
    """The current time in UTC without tzinfo, like every time in the database."""
    return datetime.now(UTC).replace(tzinfo=None)


def utc_from_epoch(seconds: float | int | None) -> datetime | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, tz=UTC).replace(tzinfo=None)


def intensity_minutes(moderate: float | None, vigorous: float | None) -> float | None:
    """Garmin counts vigorous minutes twice."""
    if moderate is None and vigorous is None:
        return None
    return (moderate or 0) + 2 * (vigorous or 0)


def valid_stress(value: float | None) -> float | None:
    """Garmin sends a negative number when it could not measure stress."""
    return value if value is not None and value >= 0 else None


def _apply(obj: Any, values: dict[str, Any]) -> None:
    for key, value in values.items():
        if value is not None:
            setattr(obj, key, value)


def _upsert(db: Session, model: type, pk: Any, values: dict[str, Any]):
    obj = db.get(model, pk)
    if obj is None:
        pk_name = model.__mapper__.primary_key[-1].key  # The first is user_id, which the session fills in.
        obj = model(**{pk_name: pk})
        db.add(obj)
    _apply(obj, values)
    return obj


def upsert_daily(db: Session, day: date, **values: Any) -> DailySummary:
    return _upsert(db, DailySummary, day, values)


def upsert_sleep(db: Session, day: date, **values: Any) -> Sleep:
    return _upsert(db, Sleep, day, values)


SLEEP_STAGES = ("deep", "light", "rem", "awake")


def sleep_stages(spans) -> list[list] | None:
    """Clean stage spans of (start epoch s, end epoch s, stage): known stages only, in order, without empty spans."""
    out = sorted(
        [int(start), int(end), stage]
        for start, end, stage in spans
        if stage in SLEEP_STAGES and start is not None and end is not None and end > start
    )
    return out or None


def upsert_hrv(db: Session, day: date, **values: Any) -> Hrv:
    return _upsert(db, Hrv, day, values)


def upsert_body_comp(db: Session, measured_at: datetime, **values: Any) -> BodyComp:
    return _upsert(db, BodyComp, measured_at, values)


def upsert_user_metrics(db: Session, day: date, **values: Any) -> UserMetrics:
    return _upsert(db, UserMetrics, day, values)


def set_hr_hourly(db: Session, samples_local: Iterable[tuple[datetime, float]]) -> None:
    """Replace hourly HR aggregates for every hour touched by `samples_local`.

    Garmin re-sends the full day on each sync, so hours are replaced, not added.
    """
    buckets: dict[datetime, list[float]] = {}
    for ts, bpm in samples_local:
        if bpm is None or bpm <= 0:
            continue
        buckets.setdefault(ts.replace(minute=0, second=0, microsecond=0), []).append(float(bpm))
    for hour, values in buckets.items():
        _upsert(db, HrHourly, hour, {"hr_sum": sum(values), "hr_count": len(values), "hr_max": max(values)})


def upsert_activity(db: Session, start_time: datetime, samples: list[dict] | None = None, **values: Any) -> Activity:
    """Insert or merge an activity keyed by UTC start time.

    `samples` replaces existing samples only when the new set is larger, so a
    detailed FIT import is not overwritten by a sparser API payload.
    """
    act = db.query(Activity).filter(Activity.start_time == start_time).one_or_none()
    if act is None:
        act = Activity(start_time=start_time)
        db.add(act)
    _apply(act, values)
    if samples and len(samples) > len(act.samples):
        act.samples = [ActivitySample(**s) for s in samples]
        if act.id is not None:  # New samples: the cached best efforts no longer hold.
            db.query(BestEffort).filter(BestEffort.activity_id == act.id).delete()
    return act


def local_day(utc: datetime, tz_offset_s: int) -> date:
    return (utc + timedelta(seconds=tz_offset_s)).date()
