import io
import json
import zipfile
from datetime import date, datetime, timezone

from fit_tool.fit_file_builder import FitFileBuilder
from fit_tool.profile.messages.file_id_message import FileIdMessage
from fit_tool.profile.messages.record_message import RecordMessage
from fit_tool.profile.messages.session_message import SessionMessage
from fit_tool.profile.profile_type import FileType, Manufacturer, Sport

from app.ingest.fit import import_fit, import_zip
from app.models import Activity, DailySummary, Sleep

START = datetime(2026, 11, 20, 7, 0, tzinfo=timezone.utc)


def make_fit() -> bytes:
    ms = int(START.timestamp() * 1000)
    b = FitFileBuilder(auto_define=True, min_string_size=50)
    fid = FileIdMessage()
    fid.type = FileType.ACTIVITY
    fid.manufacturer = Manufacturer.DEVELOPMENT.value
    fid.product = 0
    fid.time_created = ms
    fid.serial_number = 1
    b.add(fid)
    for i in range(60):
        r = RecordMessage()
        r.timestamp = ms + i * 1000
        r.position_lat = 52.37 + i * 1e-5
        r.position_long = 4.89
        r.heart_rate = 140
        b.add(r)
    s = SessionMessage()
    s.timestamp = ms + 60000
    s.start_time = ms
    s.sport = Sport.RUNNING
    s.total_elapsed_time = 60
    s.total_timer_time = 60
    s.total_distance = 250
    s.avg_heart_rate = 140
    b.add(s)
    return b.build().to_bytes()


def test_import_fit(db):
    assert import_fit(db, io.BytesIO(make_fit()))
    db.commit()
    a = db.query(Activity).one()
    assert a.start_time == START.replace(tzinfo=None)
    assert a.activity_type == "running" and a.source == "fit"
    assert len(a.samples) == 60
    assert abs(a.samples[0].lat - 52.37) < 1e-4


def test_fit_and_api_merge(db):
    from app.ingest.normalize import upsert_activity

    upsert_activity(db, START.replace(tzinfo=None), name="Morning run", source="api")
    db.commit()
    import_fit(db, io.BytesIO(make_fit()))
    db.commit()
    a = db.query(Activity).one()
    assert a.name == "Morning run" and len(a.samples) == 60


def test_import_export_zip(db):
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("run.fit", make_fit())
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("DI_CONNECT/DI-Connect-Uploaded-Files/UploadedFiles_0-_Part1.zip", inner.getvalue())
        z.writestr(
            "DI_CONNECT/DI-Connect-Aggregator/UDSFile_2026-11-01_2026-12-01.json",
            json.dumps([{
                "calendarDate": "2026-11-20", "totalSteps": 9000, "restingHeartRate": 50,
                "wellnessStartTimeGmt": "2026-11-19T23:00:00.0", "wellnessStartTimeLocal": "2026-11-20T00:00:00.0",
                "allDayStress": {"aggregatorList": [{"type": "TOTAL", "averageStressLevel": 28}]},
                "bodyBattery": {"bodyBatteryStatList": [{"bodyBatteryStatType": "HIGHEST", "statsValue": 88}, {"bodyBatteryStatType": "LOWEST", "statsValue": 20}]},
            }]),
        )
        z.writestr(
            "DI_CONNECT/DI-Connect-Wellness/2026-11-01_2026-12-01_123_sleepData.json",
            json.dumps([{
                "calendarDate": "2026-11-20", "sleepStartTimestampGMT": "2026-11-19T22:00:00.0",
                "sleepEndTimestampGMT": "2026-11-20T06:00:00.0", "deepSleepSeconds": 5000, "lightSleepSeconds": 15000,
                "remSleepSeconds": 6000, "awakeSleepSeconds": 1200, "sleepScores": {"overallScore": 77},
            }]),
        )
    stats = import_zip(db, outer)
    assert stats["activities"] == 1
    d = db.get(DailySummary, date(2026, 11, 20))
    assert d.steps == 9000 and d.stress_avg == 28 and d.body_battery_high == 88
    s = db.get(Sleep, date(2026, 11, 20))
    assert s.score == 77 and s.tz_offset_s == 3600 and s.duration_s == 8 * 3600 - 1200


def test_sleep_without_offset_keeps_stored_offset(db):
    from app.ingest.fit import import_sleep

    day = date(2026, 11, 20)
    row = {"calendarDate": "2026-11-20", "sleepStartTimestampGMT": "2026-11-19T16:00:00.0", "sleepEndTimestampGMT": "2026-11-19T23:00:00.0"}
    import_sleep(db, [row], {day: 25200})
    db.commit()
    import_sleep(db, [row], {})
    db.commit()
    assert db.get(Sleep, day).tz_offset_s == 25200
