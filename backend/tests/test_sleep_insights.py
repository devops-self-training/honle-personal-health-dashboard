from datetime import date, datetime, timedelta

from app.insights.sleep import build
from app.models import Activity, DailySummary, Hrv, Sleep

TODAY = date(2026, 12, 14)
SETTINGS = {"sleep_target_h": 8.0, "max_hr": 190.0}


def night(i, hours=8.0, bed_hour=23, deep=0.18, rem=0.22, score=80):
    day = TODAY - timedelta(days=i)
    start = datetime.combine(day - timedelta(days=1), datetime.min.time()) + timedelta(hours=bed_hour)
    dur = hours * 3600
    return Sleep(day=day, start_time=start, end_time=start + timedelta(seconds=dur), tz_offset_s=0,
                 duration_s=dur, deep_s=dur * deep, rem_s=dur * rem, score=score)


def ids(items):
    return {(i["id"], i["level"]) for i in items}


def test_healthy_week_has_no_warnings():
    sleeps = [night(i) for i in range(14)]
    out = build(sleeps, [], [], [], SETTINGS, TODAY)
    assert not [i for i in out if i["level"] == "warn"]
    assert ("sleep_debt", "good") in ids(out)


def test_short_sleep_gives_debt_warning_with_numbers():
    out = build([night(i, hours=6.5) for i in range(7)], [], [], [], SETTINGS, TODAY)
    debt = next(i for i in out if i["id"] == "sleep_debt")
    assert debt["level"] == "warn" and debt["numbers"]["debt_hours"] == 10.5


def test_irregular_bedtime_across_midnight():
    sleeps = [night(i, bed_hour=21 if i % 2 else 25) for i in range(14)]
    out = build(sleeps, [], [], [], SETTINGS, TODAY)
    assert ("consistency", "warn") in ids(out)


def test_bedtime_around_midnight_is_consistent():
    sleeps = [night(i, bed_hour=23.5 if i % 2 else 24.5) for i in range(14)]
    out = build(sleeps, [], [], [], SETTINGS, TODAY)
    assert ("consistency", "info") in ids(out)


def test_low_deep_and_rem():
    out = build([night(i, deep=0.08, rem=0.12) for i in range(14)], [], [], [], SETTINGS, TODAY)
    assert {("deep_sleep", "warn"), ("rem_sleep", "warn")} <= ids(out)


def test_hrv_drop_and_rhr_rise():
    hrv = [Hrv(day=TODAY - timedelta(days=i), last_night_avg=45 if i < 3 else 60) for i in range(30)]
    daily = [DailySummary(day=TODAY - timedelta(days=i), resting_hr=60 if i < 3 else 50) for i in range(30)]
    out = build([night(i) for i in range(14)], daily, hrv, [], SETTINGS, TODAY)
    assert {("hrv_drop", "warn"), ("rhr_rise", "warn")} <= ids(out)


def test_late_hard_workouts():
    sleeps = [night(i, score=65 if i % 3 == 0 else 85) for i in range(21)]
    acts = [
        Activity(start_time=s.start_time - timedelta(hours=2), duration_s=3600, avg_hr=160)
        for s in sleeps if s.score == 65
    ]
    out = build(sleeps, [], [], acts, SETTINGS, TODAY)
    assert ("late_workouts", "warn") in ids(out)
