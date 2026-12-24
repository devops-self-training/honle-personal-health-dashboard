from datetime import date, datetime, timedelta

import pytest

from app.ingest.normalize import upsert_activity, upsert_daily
from app.insights import training
from app.models import BestEffort, Goal

NOON = datetime.combine(date.today(), datetime.min.time()) + timedelta(hours=12)


def ago(days):
    return NOON - timedelta(days=days)


def run(db, start, speeds, **values):
    """A run with one GPS sample per second, heading north at the given speeds (m/s)."""
    lat, samples = 10.0, [dict(ts=start, lat=10.0, lon=106.0)]
    for i, v in enumerate(speeds):
        lat += v / 111194.93
        samples.append(dict(ts=start + timedelta(seconds=i + 1), lat=lat, lon=106.0, speed_mps=v))
    a = upsert_activity(db, start, samples=samples, activity_type="running", distance_m=sum(speeds), duration_s=len(speeds), **values)
    db.commit()
    return a


def test_load_compares_week_with_usual_week(authed, db):
    for d in range(0, 40, 2):
        upsert_activity(db, ago(d), activity_type="running", duration_s=1800, avg_hr=140)
    upsert_activity(db, ago(1), activity_type="yoga", duration_s=1800)
    db.commit()
    steady = authed.get("/api/training/load", params={"days": 30}).json()
    assert steady["as_of"] == date.today().isoformat() and len(steady["trend"]) == 30
    assert steady["status"] == "steady" and steady["activities_without_hr"] == 1

    upsert_activity(db, ago(3), activity_type="running", duration_s=14400, avg_hr=170)
    db.commit()
    assert authed.get("/api/training/load").json()["status"] in ("rising", "high")


def test_load_needs_history_and_stops_at_last_synced_day(authed, db):
    empty = authed.get("/api/training/load").json()
    assert empty["week"] == 0 and empty["ratio"] is None and empty["status"] is None
    for d in (10, 12, 14):
        upsert_activity(db, ago(d), activity_type="running", duration_s=1800, avg_hr=140)
    upsert_daily(db, date.today() - timedelta(days=9), steps=1)
    db.commit()
    r = authed.get("/api/training/load").json()
    assert r["as_of"] == (date.today() - timedelta(days=9)).isoformat()
    assert r["week"] > 0 and r["usual_week"] is None and r["ratio"] is None


def test_fastest_finds_the_quick_stretch(db):
    a = run(db, ago(1), [2.5] * 800 + [4.0] * 250 + [2.5] * 800)
    t = training.track([(s.ts, s.lat, s.lon, s.speed_mps) for s in a.samples], a.distance_m)
    assert training.fastest(*t, 1000) == pytest.approx(250, abs=1)
    assert training.fastest(*t, 10000) is None


def test_exact_distance_counts_and_gps_jump_does_not(db):
    a = run(db, ago(1), [2.5] * 400)
    rows = [[s.ts, s.lat, s.lon, s.speed_mps] for s in a.samples]
    assert training.fastest(*training.track(rows, a.distance_m), 1000) == pytest.approx(400, abs=1)
    rows[200][1] += 0.01  # One point 1.1 km away.
    assert training.fastest(*training.track(rows, a.distance_m), 1000) == pytest.approx(400, abs=2)
    assert training.track(rows, a.distance_m * 2) is None


def test_records_endpoint_and_cache_refresh(authed, db):
    slow = run(db, ago(5), [2.5] * 2100, name="Slow 5k")
    run(db, ago(2), [3.0] * 400, name="Quick 1k")
    upsert_activity(db, ago(1), activity_type="cycling", distance_m=20000, duration_s=1800)
    db.commit()
    one, five, ten = authed.get("/api/training/records").json()
    assert [e["name"] for e in one["efforts"]] == ["Quick 1k", "Slow 5k"]
    assert five["efforts"][0]["seconds"] == pytest.approx(2000, abs=2) and ten["efforts"] == []

    # A fuller recording of the same run replaces its cached efforts.
    run(db, ago(5), [4.0] * 2200)
    db.expire_all()
    assert db.query(BestEffort).filter_by(activity_id=slow.id).count() == 0
    five = authed.get("/api/training/records").json()[1]
    assert five["efforts"][0]["seconds"] == pytest.approx(1250, abs=2)


def test_goal_lifecycle(authed, db):
    deadline = (date.today() + timedelta(days=30)).isoformat()
    run(db, ago(3), [4.0] * 1300)  # Before the goal: does not count.
    body = {"kind": "run_time", "distance_m": 5000, "target_s": 1500, "deadline": deadline}
    goal_id = authed.post("/api/goals", json=body).json()["id"]
    g = authed.get("/api/goals").json()[0]
    assert (g["status"], g["best"], g["days_left"]) == ("active", None, 30)

    run(db, ago(0), [3.0] * 1700)
    g = authed.get("/api/goals").json()[0]
    assert g["status"] == "active" and g["best"] == pytest.approx(1667, abs=2)
    run(db, ago(0) + timedelta(hours=3), [4.0] * 1300)
    g = authed.get("/api/goals").json()[0]
    assert g["status"] == "achieved" and g["best"] == pytest.approx(1250, abs=2)

    assert authed.delete(f"/api/goals/{goal_id}").status_code == 200
    assert authed.delete(f"/api/goals/{goal_id}").status_code == 404


def test_distance_goal_missed_after_deadline(db):
    today = date.today()
    db.add(Goal(kind="run_distance", distance_m=10000, start_day=today - timedelta(days=20), deadline=today - timedelta(days=5)))
    upsert_activity(db, ago(8), activity_type="running", distance_m=8000)
    upsert_activity(db, ago(2), activity_type="running", distance_m=12000)  # Too late.
    db.commit()
    g = training.goals(db)[0]
    assert (g["status"], g["best"], g["days_left"]) == ("missed", 8000, 0)


@pytest.mark.parametrize(
    "change",
    [{"distance_m": 7000}, {"target_s": None}, {"target_s": 5}, {"kind": "swim"}, {"deadline": "2020-01-01"}],
)
def test_invalid_goals_rejected(authed, change):
    body = {"kind": "run_time", "distance_m": 5000, "target_s": 1500, "deadline": (date.today() + timedelta(days=9)).isoformat()}
    assert authed.post("/api/goals", json={**body, **change}).status_code in (400, 422)


def test_endpoints_need_login(client):
    for path in ("/api/training/load", "/api/training/records", "/api/goals", "/api/journal", "/api/journal/effects"):
        assert client.get(path).status_code == 401
