"""Compare the night after a tagged day with the night after an untagged one."""

import statistics
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app import clock
from app.models import DailySummary, Hrv, JournalEntry, Sleep

TAGS = ("alcohol", "late_caffeine", "late_meal", "stress", "illness", "travel")
MIN_WITH = 3
MIN_WITHOUT = 5


def effects(db: Session, days: int = 180, today: date | None = None) -> list[dict]:
    """Per tag, the average next-night sleep, HRV and resting heart rate with and without it.

    Only days with a journal entry count: a day without one says nothing about what happened.
    """
    since = (today or clock.today()) - timedelta(days=days)
    entries = db.query(JournalEntry).filter(JournalEntry.day >= since).all()
    sleep = {s.day: s for s in db.query(Sleep).filter(Sleep.day > since)}
    hrv = {h.day: h.last_night_avg for h in db.query(Hrv).filter(Hrv.day > since)}
    resting = {d.day: d.resting_hr for d in db.query(DailySummary).filter(DailySummary.day > since)}

    def night(day: date) -> dict:
        s = sleep.get(day)
        return {
            "sleep_h": s.duration_s / 3600 if s and s.duration_s else None,
            "sleep_score": s.score if s else None,
            "hrv": hrv.get(day),
            "resting_hr": resting.get(day),
        }

    # Sleep, HRV and resting HR are stored under the wake-up date, so the night after a day is the next date.
    nights = [(set(e.tags), night(e.day + timedelta(days=1))) for e in entries]
    out = []
    for tag in TAGS:
        metrics = []
        for metric in ("sleep_score", "sleep_h", "hrv", "resting_hr"):
            with_tag = [n[metric] for tags, n in nights if tag in tags and n[metric] is not None]
            without = [n[metric] for tags, n in nights if tag not in tags and n[metric] is not None]
            if len(with_tag) >= MIN_WITH and len(without) >= MIN_WITHOUT:
                metrics.append(
                    {
                        "metric": metric,
                        "with_tag": round(statistics.fmean(with_tag), 1),
                        "without": round(statistics.fmean(without), 1),
                        "nights_with": len(with_tag),
                        "nights_without": len(without),
                    }
                )
        out.append({"tag": tag, "days": sum(tag in tags for tags, _ in nights), "metrics": metrics})
    return out
