from datetime import date, timedelta
from typing import Any

from sqlalchemy import inspect

from app import clock


def row(obj: Any, **extra) -> dict:
    out = {c.key: getattr(obj, c.key) for c in inspect(obj).mapper.column_attrs if c.key != "user_id"}
    out.update(extra)
    return out


def date_range(from_: date | None, to: date | None, default_days: int = 90) -> tuple[date, date]:
    to = to or clock.today()
    from_ = from_ or to - timedelta(days=default_days)
    return from_, to


def activity_dict(a) -> dict:
    local = a.start_time + timedelta(seconds=a.tz_offset_s or 0)
    pace = 1000 / a.avg_speed_mps / 60 if a.avg_speed_mps else None
    d = row(a, start_local=local, pace_min_per_km=pace)
    d.pop("tz_offset_s", None)
    return d
