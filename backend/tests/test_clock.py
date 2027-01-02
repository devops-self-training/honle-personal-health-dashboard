from datetime import UTC, date, datetime, timedelta

import pytest

from app import clock
from app.garmin import personal
from app.models import Job


class FixedDatetime(datetime):
    """20:00 UTC on 1 March: already 2 March in Vietnam, still 1 March in New York."""

    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 3, 1, 20, 0, tzinfo=tz)


@pytest.fixture()
def evening_utc(monkeypatch):
    monkeypatch.setattr(clock, "datetime", FixedDatetime)


@pytest.mark.parametrize(("header", "offset"), [("420", 420), ("-300", -300), ("0", 0), ("840", 840), (None, None), ("", None), ("900", None), ("-721", None), ("+420", None), ("abc", None), ("٤٢٠", None)])
def test_parse_offset(header, offset):
    assert clock.parse_offset(header) == offset


def test_today_follows_the_offset(evening_utc):
    with clock.use_offset(420):
        assert clock.today() == date(2026, 3, 2)
    with clock.use_offset(-300):
        assert clock.today() == date(2026, 3, 1)
    assert clock.today() == date.today()  # no offset: the server's own day


def test_goal_starts_on_the_users_day(authed, evening_utc):
    goal = {"kind": "run_distance", "distance_m": 5000, "deadline": "2026-03-01"}
    assert authed.post("/api/goals", json=goal, headers={"X-UTC-Offset": "420"}).status_code == 400
    assert authed.post("/api/goals", json=goal, headers={"X-UTC-Offset": "-300"}).status_code == 200


def test_sync_job_ends_on_the_users_day(db, monkeypatch, evening_utc):
    ends = []

    class Api:
        def __init__(self, _key): ...
        def close(self): ...

    def sync(_db, _api, _start, end, _job):
        ends.append(end)
        raise RuntimeError("stop here")

    monkeypatch.setattr(personal, "stored_key", lambda _db: "key")
    monkeypatch.setattr(personal, "PersonalApi", Api)
    monkeypatch.setattr(personal, "sync", sync)
    job = Job(kind="sync", status="queued")
    db.add(job)
    db.commit()
    personal.run_sync_job(job.id, db.user_id, 2, tz_offset=420)
    assert ends == [date(2026, 3, 2)]
    assert clock.current_offset.get() is None


def test_offset_is_the_real_clock():
    with clock.use_offset(0):
        assert abs(clock.today() - datetime.now(UTC).date()) <= timedelta(days=1)
