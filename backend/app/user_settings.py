"""User-editable settings stored in the `setting` table."""

import math

from sqlalchemy.orm import Session

from app.i18n import tr
from app.models import Setting

DEFAULTS: dict[str, float] = {
    "sleep_target_h": 8.0,
    "max_hr": 190.0,
    "resting_hr": 55.0,
    "backfill_days": 730.0,
    # Goals: what a full bar means on the Goals card of the dashboard.
    "steps_goal": 10000.0,
    "week_intensity_goal_min": 150.0,
    "run_goal_km": 10.0,
    "week_goal_km": 30.0,
}


def get_all(db: Session) -> dict[str, float]:
    out = dict(DEFAULTS)
    for row in db.query(Setting).all():
        if row.key in DEFAULTS:
            out[row.key] = float(row.value)
    return out


def update(db: Session, values: dict[str, float]) -> dict[str, float]:
    for key, value in values.items():
        if key not in DEFAULTS:
            raise KeyError(key)
        # NaN would also break every JSON response that includes the settings.
        if not math.isfinite(value) or value <= 0:
            raise ValueError(tr("settings.must_be_positive", key=key))
    for key, value in values.items():
        row = db.get(Setting, key)
        if row is None:
            row = Setting(key=key)
            db.add(row)
        row.value = str(float(value))
    db.commit()
    return get_all(db)


def hr_zones(max_hr: float) -> list[tuple[str, float, float]]:
    """Five zones as % of max HR (Garmin default scheme)."""
    bounds = [0.5, 0.6, 0.7, 0.8, 0.9, 10.0]
    return [(f"Z{i + 1}", bounds[i] * max_hr, bounds[i + 1] * max_hr) for i in range(5)]
