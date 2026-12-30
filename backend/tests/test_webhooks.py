from datetime import date, datetime

from app.db import system_session
from app.models import Activity, BodyComp, DailySummary, HrHourly, Hrv, RawPayload, Sleep

URL = "/garmin/push/hook-secret"

DAILY = {
    "dailies": [
        {
            "userId": "user-1",
            "summaryId": "x",
            "calendarDate": "2026-12-01",
            "startTimeInSeconds": 1796083200,  # 2026-12-01T00:00:00Z
            "startTimeOffsetInSeconds": 3600,
            "steps": 12034,
            "restingHeartRateInBeatsPerMinute": 52,
            "activeKilocalories": 600,
            "bmrKilocalories": 1700,
            "averageStressLevel": 31,
            "moderateIntensityDurationInSeconds": 1200,
            "vigorousIntensityDurationInSeconds": 600,
            "timeOffsetHeartRateSamples": {"0": 60, "15": 62, "3600": 80},
        }
    ]
}


def test_wrong_secret_is_404(client):
    assert client.post("/garmin/push/nope/dailies", json=DAILY).status_code == 404


def test_unknown_type_is_404(client):
    assert client.post(f"{URL}/bogus", json={}).status_code == 404


def test_dailies_stored_and_normalised(client, db, connected):
    r = client.post(f"{URL}/dailies", json=DAILY)
    assert r.status_code == 200
    db.expire_all()
    with system_session() as system:
        raw = system.query(RawPayload).one()
    assert raw.processed and raw.error is None and raw.user_id == db.user_id
    d = db.get(DailySummary, date(2026, 12, 1))
    assert d.steps == 12034 and d.resting_hr == 52 and d.calories == 2300
    assert d.intensity_minutes == 40  # 20 moderate + 2 * 10 vigorous
    # Local hours: offset +1h, so samples land at 01:00 and 02:00 local.
    hours = {h.hour_local: h for h in db.query(HrHourly)}
    assert hours[datetime(2026, 12, 1, 1)].hr_count == 2
    assert hours[datetime(2026, 12, 1, 2)].hr_sum == 80


def test_resend_replaces_hourly_not_adds(client, db, connected):
    client.post(f"{URL}/dailies", json=DAILY)
    client.post(f"{URL}/dailies", json=DAILY)
    db.expire_all()
    assert db.get(HrHourly, datetime(2026, 12, 1, 1)).hr_count == 2


def test_other_user_ignored(client, db, connected):
    body = {"dailies": [{**DAILY["dailies"][0], "userId": "intruder"}]}
    assert client.post(f"{URL}/dailies", json=body).status_code == 200
    db.expire_all()
    assert db.query(DailySummary).count() == 0


def test_sleep_hrv_body(client, db, connected):
    client.post(
        f"{URL}/sleeps",
        json={"sleeps": [{
            "userId": "user-1", "calendarDate": "2026-12-02", "startTimeInSeconds": 1796164200,
            "startTimeOffsetInSeconds": 3600, "durationInSeconds": 27000, "deepSleepDurationInSeconds": 5400,
            "lightSleepDurationInSeconds": 14400, "remSleepInSeconds": 6000, "awakeDurationInSeconds": 1200,
            "overallSleepScore": {"value": 82, "qualifierKey": "GOOD"},
            "sleepLevelsMap": {
                "light": [{"startTimeInSeconds": 1796164200, "endTimeInSeconds": 1796166000}],
                "deep": [{"startTimeInSeconds": 1796166000, "endTimeInSeconds": 1796169600}],
                "unmeasurable": [{"startTimeInSeconds": 1796169600, "endTimeInSeconds": 1796169660}],
            },
        }]},
    )
    client.post(f"{URL}/hrv", json={"hrv": [{"userId": "user-1", "calendarDate": "2026-12-02", "lastNightAvg": 61, "lastNight5MinHigh": 90}]})
    client.post(f"{URL}/bodyComps", json={"bodyComps": [{"userId": "user-1", "measurementTimeInSeconds": 1796198400, "weightInGrams": 72500, "bodyFatInPercent": 15.2}]})
    db.expire_all()
    s = db.get(Sleep, date(2026, 12, 2))
    assert s.score == 82 and s.deep_s == 5400 and s.tz_offset_s == 3600
    assert s.stages == [[1796164200, 1796166000, "light"], [1796166000, 1796169600, "deep"]]
    assert db.get(Hrv, date(2026, 12, 2)).last_night_avg == 61
    assert db.query(BodyComp).one().weight_kg == 72.5


def test_activity_details_with_gps(client, db, connected):
    start = 1796126400
    body = {"activityDetails": [{
        "userId": "user-1", "activityId": 99,
        "summary": {"activityId": 99, "activityType": "RUNNING", "startTimeInSeconds": start, "durationInSeconds": 120,
                    "distanceInMeters": 500, "averageHeartRateInBeatsPerMinute": 150, "averageSpeedInMetersPerSecond": 4.0},
        "samples": [
            {"startTimeInSeconds": start + i, "latitudeInDegree": 52.37 + i * 1e-5, "longitudeInDegree": 4.89, "heartRate": 140 + i}
            for i in range(0, 120, 5)
        ],
    }]}
    client.post(f"{URL}/activityDetails", json=body)
    db.expire_all()
    a = db.query(Activity).one()
    assert a.activity_type == "running" and a.garmin_activity_id == 99 and len(a.samples) == 24


def test_deregistration_disconnects(client, db, connected):
    client.post(f"{URL}/deregistrations", json={"deregistrations": [{"userId": "user-1"}]})
    db.expire_all()
    from app.garmin.oauth import get_account

    assert get_account(db).connected is False


def test_data_dropped_before_connect(client, db):
    assert client.post(f"{URL}/dailies", json=DAILY).status_code == 200
    db.expire_all()
    assert db.query(DailySummary).count() == 0
