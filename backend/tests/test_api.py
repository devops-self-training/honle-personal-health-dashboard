from datetime import date, datetime, timedelta

from app.ingest.normalize import upsert_activity, upsert_daily, upsert_sleep, upsert_user_metrics, utc_now


def seed(db):
    today = date.today()
    for i in range(10):
        day = today - timedelta(days=i)
        upsert_daily(db, day, steps=8000 + i, resting_hr=50, intensity_minutes=10)
        upsert_sleep(db, day, duration_s=7 * 3600, score=75, start_time=datetime.combine(day, datetime.min.time()) - timedelta(hours=1), end_time=datetime.combine(day, datetime.min.time()) + timedelta(hours=6))
    start = utc_now().replace(microsecond=0) - timedelta(days=1)
    samples = [dict(ts=start + timedelta(seconds=i), lat=52.37 + i * 1e-5, lon=4.89, hr=150) for i in range(100)]
    upsert_activity(db, start, samples=samples, activity_type="running", distance_m=5000, duration_s=1500, avg_hr=150)
    db.commit()


def test_requires_login(client):
    assert client.get("/api/dashboard").status_code == 401


def test_bad_password(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "nope"}).status_code == 401


def test_dashboard_and_pages(authed, db):
    seed(db)
    d = authed.get("/api/dashboard").json()
    assert d["tiles"]["steps"]["value"] == 8000
    assert d["tiles"]["week_distance_m"]["value"] == 5000
    # Seven days of ten seeded days, 10 minutes each.
    assert d["tiles"]["week_intensity_min"]["value"] == 70
    assert d["tiles"]["last_run_m"]["value"] == 5000 and d["tiles"]["last_run_m"]["date"]
    assert d["goals"]["steps"] == 10000 and d["goals"]["sleep_h"] == 8
    assert len(d["trend"]) == 10 and d["recent"][0]["activity_type"] == "running"

    acts = authed.get("/api/activities").json()
    assert acts["total"] == 1
    detail = authed.get(f"/api/activities/{acts['items'][0]['id']}").json()
    assert len(detail["samples"]) == 100
    assert sum(z["seconds"] for z in detail["zones"]) == 99

    assert len(authed.get("/api/health/daily").json()) == 10
    assert len(authed.get("/api/sleep").json()) == 10
    assert isinstance(authed.get("/api/sleep/insights").json(), list)
    assert authed.get("/api/body").status_code == 200


def test_dashboard_without_data(authed):
    tiles = authed.get("/api/dashboard").json()["tiles"]
    assert tiles["last_run_m"] == {"value": None, "date": None}
    assert tiles["week_intensity_min"]["value"] is None and tiles["hrv_status"]["value"] is None


def test_settings_roundtrip(authed):
    assert authed.put("/api/settings", json={"max_hr": 185}).json()["max_hr"] == 185
    assert authed.put("/api/settings", json={"bogus": 1}).status_code == 400
    for bad in ("0", "-5", "NaN", "Infinity"):
        r = authed.put("/api/settings", content=f'{{"max_hr": 180, "steps_goal": {bad}}}', headers={"Content-Type": "application/json"})
        assert r.status_code == 400
    # A rejected update changes nothing.
    assert authed.get("/api/settings").json()["max_hr"] == 185


def test_garmin_status(authed):
    s = authed.get("/api/garmin/status").json()
    assert s["connected"] is False
    assert s["portal"]["webhooks"]["dailies"] == "https://example.test/garmin/push/hook-secret/dailies"


def test_startup_fails_interrupted_jobs(db):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.models import Job

    db.add(Job(kind="sync", status="running"))
    db.commit()
    with TestClient(app):
        pass
    db.expire_all()
    job = db.query(Job).one()
    assert job.status == "error" and "restart" in job.detail


def test_sleep_night_detail(authed, db):
    seed(db)
    day = date.today()
    start = datetime.combine(day, datetime.min.time()) - timedelta(hours=1)
    epoch = int((start - datetime(1970, 1, 1)).total_seconds())
    upsert_sleep(db, day, tz_offset_s=3600, stages=[[epoch, epoch + 600, "awake"], [epoch + 600, epoch + 3600, "deep"]])
    db.commit()

    nights = authed.get("/api/sleep").json()
    assert "stages" not in nights[-1]
    assert nights[-1]["has_stages"] is True

    night = authed.get(f"/api/sleep/night/{day}").json()
    # Stored in UTC; served in local time, one hour ahead here.
    local = datetime.combine(day, datetime.min.time())
    assert night["stages"][0] == {"start": local.isoformat(), "end": (local + timedelta(minutes=10)).isoformat(), "stage": "awake"}
    assert night["usual"]["nights"] == 9
    assert night["usual"]["duration_s"] == 7 * 3600
    assert night["older"] == str(day - timedelta(days=1))
    assert night["newer"] is None
    assert authed.get(f"/api/sleep/night/{day - timedelta(days=30)}").status_code == 404


def test_dashboard_trend_adds_up_distance_per_local_day(authed, db):
    day = date.today() - timedelta(days=3)
    noon = datetime.combine(day, datetime.min.time()) + timedelta(hours=12)
    upsert_activity(db, noon, activity_type="running", distance_m=5000)
    # 20:00 UTC the day before is 03:00 on this day in Vietnam.
    upsert_activity(db, noon - timedelta(hours=16), activity_type="cycling", distance_m=2500, tz_offset_s=7 * 3600)
    upsert_activity(db, noon + timedelta(days=1), activity_type="yoga", duration_s=600)
    db.commit()
    trend = authed.get("/api/dashboard").json()["trend"]
    assert {r["day"]: r["distance_km"] for r in trend if "distance_km" in r} == {day.isoformat(): 7.5}


def test_dashboard_trend_has_intensity_and_vo2max(authed, db):
    day = date.today() - timedelta(days=3)
    upsert_daily(db, day, intensity_minutes=25)
    upsert_user_metrics(db, day, vo2max=48.5)
    # A day with only a fitness age has nothing to show here.
    upsert_user_metrics(db, day - timedelta(days=1), fitness_age=30)
    db.commit()
    [row] = authed.get("/api/dashboard").json()["trend"]
    assert row["day"] == day.isoformat()
    assert row["intensity_min"] == 25
    assert row["vo2max"] == 48.5
