from datetime import date, datetime, timedelta

from app.ingest.normalize import upsert_activity, upsert_daily, upsert_sleep, set_hr_hourly


def seed(db):
    today = date.today()
    for i in range(10):
        day = today - timedelta(days=i)
        upsert_daily(db, day, steps=8000 + i, resting_hr=50, intensity_minutes=10)
        upsert_sleep(db, day, duration_s=7 * 3600, score=75, start_time=datetime.combine(day, datetime.min.time()) - timedelta(hours=1), end_time=datetime.combine(day, datetime.min.time()) + timedelta(hours=6))
    start = datetime.utcnow().replace(microsecond=0) - timedelta(days=1)
    samples = [dict(ts=start + timedelta(seconds=i), lat=52.37 + i * 1e-5, lon=4.89, hr=150) for i in range(100)]
    upsert_activity(db, start, samples=samples, activity_type="running", distance_m=5000, duration_s=1500, avg_hr=150)
    set_hr_hourly(db, [(datetime.combine(today, datetime.min.time()) + timedelta(hours=8, minutes=m), 70) for m in range(60)])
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


def test_heatmaps(authed, db):
    seed(db)
    cal = authed.get("/api/heatmap/calendar", params={"metric": "steps"}).json()
    assert len(cal["data"]) >= 1
    assert authed.get("/api/heatmap/calendar", params={"metric": "nope"}).status_code == 400
    hr = authed.get("/api/heatmap/hr").json()
    assert [8, date.today().weekday(), 70.0] in hr["cells"]
    routes = authed.get("/api/heatmap/routes").json()
    assert routes["points"] and sum(p[2] for p in routes["points"]) == 100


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
    assert s["webhooks"]["dailies"] == "https://example.test/garmin/push/hook-secret/dailies"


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
