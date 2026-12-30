"""Garmin Connect Personal API sync, against a mocked HTTP transport.

Response shapes mirror live Personal API responses (values are synthetic).
"""

import base64
import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from app.garmin import personal
from app.models import Activity, BodyComp, DailySummary, HrHourly, Hrv, Sleep, UserMetrics
from tests.test_fit_import import START, make_fit

DAY = date(2026, 11, 20)
# Local day starts 2026-11-20T00:00 at UTC+7 = 2026-11-19T17:00Z.
DAY_START_MS = int(datetime(2026, 11, 19, 17, tzinfo=UTC).timestamp() * 1000)
GOOD_KEY = "GCDC_test-key-123"
RealPersonalApi = personal.PersonalApi


def jwt(exp=1900000000):
    body = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJub25lIn0.{body}.sig"


def fit_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("123_ACTIVITY.fit", make_fit())
    return buf.getvalue()


class FakeGarmin:
    def __init__(self):
        self.calls: list[str] = []
        self.downloads = 0
        self.expire_once = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        path, q = request.url.path, request.url.params
        self.calls.append(path)
        if path == personal.TOKEN_PATH:
            if request.headers.get("authorization") != f"ApiKey {GOOD_KEY}":
                return httpx.Response(401)
            return httpx.Response(200, text=jwt())
        if not request.headers.get("authorization", "").startswith("Bearer "):
            return httpx.Response(401)
        if self.expire_once:
            self.expire_once = False
            return httpx.Response(401)
        d = DAY.isoformat()
        if path == "/usersummary-service/v2/dailysummaries":
            return httpx.Response(200, json={"data": [{
                "calendarDate": d,
                "wellnessChronology": {"startTimestampGmt": "2026-11-19T17:00:00.0", "startTimestampLocal": "2026-11-20T00:00:00.0"},
                "movement": {"steps": {"value": 8994, "distanceInMeters": 6957.0}},
                "calories": {"burnedResting": 2160, "burnedActive": 370, "burnedTotal": 2530},
                "heartRate": {"minValue": 60, "maxValue": 137, "restingValue": 62},
                "intensityMinutes": {"moderate": 10, "vigorous": 5},
                "stress": {"avgLevel": 34},
                "bodyBattery": {"minValue": 5, "maxValue": 73},
            }]})
        if path.startswith("/metrics-service/metrics/maxmet/daily/"):
            return httpx.Response(200, json=[{"generic": {"calendarDate": d, "vo2MaxPreciseValue": 44.5, "vo2MaxValue": 44.0}, "cycling": None}])
        if path.startswith("/weight-service/weight/range/"):
            return httpx.Response(200, json={"dailyWeightSummaries": [{"summaryDate": d, "allWeightMetrics": [
                {"timestampGMT": DAY_START_MS + 3600_000, "weight": 83900.0, "bmi": None, "bodyFat": 18.5, "muscleMass": None}]}]})
        if path.startswith("/fitnessage-service/fitnessage/v2/"):
            return httpx.Response(200, json={"chronologicalAge": 27, "fitnessAge": 26.39})
        if path == "/wellness-service/wellness/dailyHeartRate":
            if q["date"] != d:
                return httpx.Response(200, json={"heartRateValues": None})
            return httpx.Response(200, json={
                "startTimestampGMT": "2026-11-19T17:00:00.0", "startTimestampLocal": "2026-11-20T00:00:00.0",
                "heartRateValues": [[DAY_START_MS + 8 * 3600_000, 60], [DAY_START_MS + 8 * 3600_000 + 120_000, 66], [DAY_START_MS, None]],
            })
        if path == "/sleep-service/sleep/dailySleep":
            if q["date"] != d:
                return httpx.Response(200, json={"calendarDate": q["date"]})
            start = DAY_START_MS - 2 * 3600_000
            return httpx.Response(200, json={
                "calendarDate": d, "sleepTimeSeconds": 15720, "sleepStartTimestampGMT": start,
                "sleepEndTimestampGMT": start + 16320_000, "sleepStartTimestampLocal": start + 7 * 3600_000,
                "deepSleepSeconds": 4500, "lightSleepSeconds": 9000, "remSleepSeconds": 2220, "awakeSleepSeconds": 600,
                "averageRespirationValue": 18.0, "sleepScores": {"overall": {"value": 54, "qualifierKey": "POOR"}},
                "sleepLevels": [
                    {"startGMT": "2026-11-19T22:00:00.0", "endGMT": "2026-11-19T22:30:00.0", "activityLevel": 1.0},
                    {"startGMT": "2026-11-19T22:30:00.0", "endGMT": "2026-11-19T23:00:00.0", "activityLevel": 0.0},
                    {"startGMT": "2026-11-19T23:00:00.0", "endGMT": "2026-11-19T23:01:00.0", "activityLevel": -1.0},
                ],
            })
        if path.startswith("/hrv-service/hrv/"):
            if not path.endswith(d):
                return httpx.Response(404)
            return httpx.Response(200, json={"hrvSummary": {"calendarDate": d, "lastNightAvg": 54, "lastNight5MinHigh": 81, "status": "BALANCED"}})
        if path == "/activitylist-service/activities/search/activities":
            if int(q["start"]) > 0:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[{
                "activityId": 123, "activityName": "Morning run", "activityType": {"typeKey": "running"},
                "startTimeGMT": START.strftime("%Y-%m-%d %H:%M:%S"), "startTimeLocal": "2026-11-20 14:00:00",
                "duration": 60.0, "distance": 250.0, "averageHR": 140.0, "aerobicTrainingEffect": 3.3,
            }])
        if path.startswith("/download-service/files/activity/"):
            self.downloads += 1
            return httpx.Response(200, content=fit_zip())
        return httpx.Response(404)

    def api(self, key=GOOD_KEY, **_):
        return RealPersonalApi(key, transport=httpx.MockTransport(self.handler), pause=0)


@pytest.fixture()
def fake(monkeypatch):
    f = FakeGarmin()
    monkeypatch.setattr(personal, "PersonalApi", lambda key, **kw: FakeGarmin.api(f, key))
    return f


def test_sync_maps_everything(db):
    f = FakeGarmin()
    stats = personal.sync(db, f.api(), date(2026, 11, 19), DAY)
    assert stats == {"days": 2, "failed_days": [], "activities": 1}
    d = db.get(DailySummary, DAY)
    assert (d.steps, d.resting_hr, d.calories, d.active_calories, d.stress_avg) == (8994, 62, 2530, 370, 34)
    assert (d.body_battery_high, d.body_battery_low, d.intensity_minutes, d.distance_m) == (73, 5, 20, 6957.0)
    h = db.get(HrHourly, datetime(2026, 11, 20, 8))
    assert h.hr_count == 2 and h.hr_sum == 126
    s = db.get(Sleep, DAY)
    assert (s.score, s.duration_s, s.deep_s, s.tz_offset_s, s.avg_respiration) == (54, 15720, 4500, 7 * 3600, 18.0)
    t = int(datetime(2026, 11, 19, 22, tzinfo=UTC).timestamp())
    assert s.stages == [[t, t + 1800, "light"], [t + 1800, t + 3600, "deep"]]
    assert db.get(Hrv, DAY).status == "BALANCED"
    m = db.get(UserMetrics, DAY)
    assert m.vo2max == 44.5 and m.fitness_age == 26.4
    b = db.query(BodyComp).one()
    assert b.weight_kg == 83.9 and b.body_fat_pct == 18.5
    a = db.query(Activity).one()
    assert (a.name, a.garmin_activity_id, a.tz_offset_s, a.training_effect) == ("Morning run", 123, 7 * 3600, 3.3)
    assert len(a.samples) == 60


def test_resync_skips_downloaded_activities(db):
    f = FakeGarmin()
    personal.sync(db, f.api(), DAY, DAY)
    personal.sync(db, f.api(), DAY, DAY)
    assert f.downloads == 1 and db.query(Activity).count() == 1


def test_expired_bearer_is_renewed(db):
    f = FakeGarmin()
    api = f.api()
    api.authenticate()
    f.expire_once = True
    assert api.get(f"/hrv-service/hrv/{DAY}")["hrvSummary"]["lastNightAvg"] == 54
    assert f.calls.count(personal.TOKEN_PATH) == 2


def test_bad_key_rejected(authed, fake):
    r = authed.put("/api/personal/key", json={"api_key": "GCDC_wrong-key-0000"})
    assert r.status_code == 400 and "rejected" in r.json()["detail"]


def test_key_endpoints_and_sync_job(authed, db, fake):
    assert authed.get("/api/personal/status").json()["has_key"] is False
    assert authed.post("/api/personal/sync", json={}).status_code == 400
    r = authed.put("/api/personal/key", json={"api_key": GOOD_KEY})
    assert r.status_code == 200 and r.json()["token_expires"]
    status = authed.get("/api/personal/status").json()
    assert status == {"has_key": True, "last_sync": None}

    from app.garmin.oauth import get_account

    db.expire_all()
    assert GOOD_KEY not in get_account(db).personal_token_enc  # encrypted at rest
    assert personal.stored_key(db) == GOOD_KEY

    job = authed.post("/api/personal/sync", json={"days": 2}).json()
    done = next(j for j in authed.get("/api/jobs").json() if j["id"] == job["id"])
    assert done["status"] == "done", done
    assert done["progress"] == 100
    assert authed.get("/api/personal/status").json()["last_sync"] == date.today().isoformat()

    assert authed.delete("/api/personal/key").status_code == 200
    assert authed.get("/api/personal/status").json()["has_key"] is False


def test_rate_limit_retries_then_succeeds(db, monkeypatch):
    waits = []
    monkeypatch.setattr(personal.time, "sleep", waits.append)
    f = FakeGarmin()
    hits = {"n": 0}
    real = f.handler

    def limited(request):
        if request.url.path.startswith("/hrv-service/") and hits["n"] < 2:
            hits["n"] += 1
            return httpx.Response(429, headers={"Retry-After": "45"} if hits["n"] == 1 else {})
        return real(request)

    api = RealPersonalApi(GOOD_KEY, transport=httpx.MockTransport(limited), pause=0)
    assert api.get(f"/hrv-service/hrv/{DAY}")["hrvSummary"]["lastNightAvg"] == 54
    assert [w for w in waits if w] == [45.0, 60.0]  # Retry-After honoured, then exponential backoff


def test_rate_limit_stops_with_resume_hint(authed, db, monkeypatch):
    monkeypatch.setattr(personal.time, "sleep", lambda s: None)
    f = FakeGarmin()
    real = f.handler
    stop_day = (date.today() - timedelta(days=2)).isoformat()

    def limited(request):
        if request.url.path == "/wellness-service/wellness/dailyHeartRate" and request.url.params["date"] >= stop_day:
            return httpx.Response(429)
        return real(request)

    monkeypatch.setattr(personal, "PersonalApi", lambda key, **kw: RealPersonalApi(key, transport=httpx.MockTransport(limited), pause=0))
    authed.put("/api/personal/key", json={"api_key": GOOD_KEY})
    job = authed.post("/api/personal/sync", json={"days": 5}).json()
    done = next(j for j in authed.get("/api/jobs").json() if j["id"] == job["id"])
    assert done["status"] == "error"
    through = (date.today() - timedelta(days=3)).isoformat()
    assert f"Data up to {through} is saved" in done["detail"] and "Days back = 3" in done["detail"]
    # The next sync resumes at the day it stopped on.
    assert authed.get("/api/personal/status").json()["last_sync"] == stop_day


def test_progress_and_wait_message(db, monkeypatch):
    from app.models import Job

    monkeypatch.setattr(personal.time, "sleep", lambda s: None)
    seen = []
    f = FakeGarmin()
    real = f.handler
    state = {"limited": False}

    def limited(request):
        if request.url.path.startswith("/hrv-service/") and not state["limited"]:
            state["limited"] = True
            return httpx.Response(429, headers={"Retry-After": "40"})
        return real(request)

    job = Job(kind="sync", status="running")
    db.add(job)
    db.commit()
    orig_commit = db.commit

    def spy():
        seen.append((job.progress, job.detail))
        orig_commit()

    monkeypatch.setattr(db, "commit", spy)
    api = RealPersonalApi(GOOD_KEY, transport=httpx.MockTransport(limited), pause=0)
    personal.sync(db, api, date(2026, 11, 19), DAY, job)
    pcts = [p for p, _ in seen if p is not None]
    assert pcts == sorted(pcts) and pcts[-1] == 100
    assert any(d and d.startswith("Garmin rate limit: waiting 40 s") for _, d in seen)


def test_server_error_retried_then_succeeds(db, monkeypatch):
    waits = []
    monkeypatch.setattr(personal.time, "sleep", waits.append)
    f = FakeGarmin()
    hits = {"n": 0}

    def flaky(request):
        if request.url.path.startswith("/hrv-service/") and hits["n"] < 2:
            hits["n"] += 1
            if hits["n"] == 1:
                raise httpx.ReadTimeout("timed out", request=request)
            return httpx.Response(504)
        return f.handler(request)

    api = RealPersonalApi(GOOD_KEY, transport=httpx.MockTransport(flaky), pause=0)
    assert api.get(f"/hrv-service/hrv/{DAY}")["hrvSummary"]["lastNightAvg"] == 54
    assert [w for w in waits if w] == [5.0, 10.0]


def test_hrv_outage_keeps_sleep_and_retries_day(authed, db, monkeypatch):
    from app.garmin.oauth import get_account
    from app.models import Hrv, Sleep

    monkeypatch.setattr(personal.time, "sleep", lambda s: None)
    f = FakeGarmin()

    def hrv_down(request):
        if request.url.path.startswith("/hrv-service/"):
            return httpx.Response(504)
        return f.handler(request)

    api = RealPersonalApi(GOOD_KEY, transport=httpx.MockTransport(hrv_down), pause=0)
    day = DAY
    stats = personal.sync(db, api, day - timedelta(days=1), day)
    assert stats["failed_days"] == [(day - timedelta(days=1)).isoformat(), day.isoformat()]
    assert db.get(Sleep, day).duration_s == 15720
    assert db.get(Hrv, day) is None

    monkeypatch.setattr(personal, "PersonalApi", lambda key, **kw: RealPersonalApi(key, transport=httpx.MockTransport(hrv_down), pause=0))
    personal.save_key(db, GOOD_KEY)
    personal.run_sync_job(personal_job(db), db.user_id, 2)
    db.expire_all()
    assert get_account(db).personal_last_sync == date.today() - timedelta(days=1)


def personal_job(db):
    from app.models import Job

    job = Job(kind="personal")
    db.add(job)
    db.commit()
    return job.id


TODAY = date(2026, 12, 24)


def ago(n):
    return TODAY - timedelta(days=n)


@pytest.mark.parametrize(
    "old, start, reached, failed, expected",
    [
        (1, 2, 0, [], 0),  # normal incremental sync
        (None, 29, 0, [], 0),  # first sync
        (20, 6, 0, [], 20),  # short sync leaves a gap: keep the marker
        (20, 21, 0, [15], 15),  # new failed day: retry it
        (15, 16, 0, [15], 0),  # old day failed again: stop retrying
        (1, 2, 0, [2, 0], 2),  # recent day: keep retrying
        (0, 364, 0, [200], 0),  # history pull does not move the marker back
        (20, 21, 10, [], 10),  # stopped part-way: resume there
        (0, 364, 200, [], 0),  # history pull stopped part-way
    ],
)
def test_next_sync_marker(old, start, reached, failed, expected):
    marker = personal.next_sync_marker(None if old is None else ago(old), ago(start), ago(reached), [ago(d).isoformat() for d in failed], TODAY)
    assert marker == ago(expected)


def test_short_sync_keeps_marker_and_says_so(db, fake):
    from app.garmin.oauth import get_account
    from app.models import Job

    personal.save_key(db, GOOD_KEY)
    old = date.today() - timedelta(days=20)
    get_account(db).personal_last_sync = old
    job_id = personal_job(db)
    personal.run_sync_job(job_id, db.user_id, 2)
    db.expire_all()
    assert get_account(db).personal_last_sync == old
    job = db.get(Job, job_id)
    assert job.status == "done" and f"Days from {old} to" in job.detail


def test_rate_limit_on_fit_download_stops_sync(db, monkeypatch):
    monkeypatch.setattr(personal.time, "sleep", lambda s: None)
    f = FakeGarmin()

    def limited(request):
        return httpx.Response(429) if request.url.path.startswith("/download-service/") else f.handler(request)

    api = RealPersonalApi(GOOD_KEY, transport=httpx.MockTransport(limited), pause=0)
    with pytest.raises(personal.RateLimited):
        personal.sync(db, api, DAY, DAY)
    assert db.query(Activity).count() == 0  # not stored without GPS, so the next sync downloads it
