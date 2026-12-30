"""Import FIT activity files and Garmin "Export your data" zip archives.

This path works without official API access. Supported inputs:
- `.fit` activity files (session + GPS/HR records).
- Garmin account export `.zip`: nested activity FIT zips, `*sleepData*.json`
  and `UDSFile*.json` daily summaries. Other export files are skipped.
"""

import io
import json
import logging
import tempfile
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import PurePosixPath
from typing import IO

import fitdecode
from sqlalchemy.orm import Session

from app.ingest import normalize as n

log = logging.getLogger(__name__)

SEMICIRCLE_TO_DEG = 180 / 2**31

# An archive says how large its entries are, but that can be a lie (a zip bomb), so reads stop at these limits.
# Read into memory: one FIT activity, or one JSON file of daily data.
MAX_FIT_BYTES = 64 * 1024**2
MAX_JSON_BYTES = 128 * 1024**2
# Garmin exports hold archives inside the archive. They go to a temporary file, not memory.
MAX_NESTED_BYTES = 4 * 1024**3
MAX_NESTING = 3


class EntryTooLarge(ValueError):
    pass


def _read_entry(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    if info.file_size > limit:
        raise EntryTooLarge(f"{info.filename} is larger than {limit} bytes")
    with zf.open(info) as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise EntryTooLarge(f"{info.filename} is larger than {limit} bytes")
    return data


def _naive_utc(value) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value


def _get(msg, *names):
    for name in names:
        if msg.has_field(name):
            value = msg.get_value(name)
            if value is not None:
                return value
    return None


def _deg(value):
    return value * SEMICIRCLE_TO_DEG if isinstance(value, int) else value


def _tz_offset(frame) -> int | None:
    """Seconds east of UTC, to the quarter hour, from an `activity` message."""
    ts, local = _get(frame, "timestamp"), _get(frame, "local_timestamp")
    if not isinstance(ts, datetime) or local is None:
        return None
    local_dt = local if isinstance(local, datetime) else datetime(1989, 12, 31) + timedelta(seconds=int(local))
    return round((local_dt.replace(tzinfo=None) - _naive_utc(ts)).total_seconds() / 900) * 900


def _sample(frame) -> dict | None:
    ts = _naive_utc(_get(frame, "timestamp"))
    if ts is None:
        return None
    return {
        "ts": ts,
        "lat": _deg(_get(frame, "position_lat")),
        "lon": _deg(_get(frame, "position_long")),
        "hr": _get(frame, "heart_rate"),
        "speed_mps": _get(frame, "enhanced_speed", "speed"),
        "cadence": _get(frame, "cadence"),
        "altitude_m": _get(frame, "enhanced_altitude", "altitude"),
    }


def import_fit(db: Session, fileobj: IO[bytes]) -> bool:
    """Import one FIT activity file. Returns False if the file has no activity session."""
    session = None
    tz_offset = None  # Unknown: keeps an offset stored earlier
    records: list[dict | None] = []
    with fitdecode.FitReader(fileobj, check_crc=fitdecode.CrcCheck.WARN) as fit:
        for frame in fit:
            if not isinstance(frame, fitdecode.FitDataMessage):
                continue
            if frame.name == "session" and session is None:
                session = frame
            elif frame.name == "activity":
                offset = _tz_offset(frame)
                tz_offset = tz_offset if offset is None else offset
            elif frame.name == "record":
                records.append(_sample(frame))
    if session is None:
        return False
    start = _naive_utc(_get(session, "start_time"))
    if start is None:
        return False
    sport = _get(session, "sport")
    n.upsert_activity(
        db,
        start,
        samples=[r for r in records if r is not None],
        activity_type=str(sport).lower() if sport is not None else "other",
        tz_offset_s=tz_offset,
        duration_s=_get(session, "total_timer_time", "total_elapsed_time"),
        distance_m=_get(session, "total_distance"),
        elevation_gain_m=_get(session, "total_ascent"),
        avg_hr=_get(session, "avg_heart_rate"),
        max_hr=_get(session, "max_heart_rate"),
        avg_speed_mps=_get(session, "enhanced_avg_speed", "avg_speed"),
        calories=_get(session, "total_calories"),
        training_effect=_get(session, "total_training_effect"),
        source="fit",
    )
    return True


def _cal_date(value) -> date | None:
    if isinstance(value, dict):
        value = value.get("date")
    if not value:
        return None
    return date.fromisoformat(str(value)[:10])


def _parse_ts(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, (int, float)):  # epoch millis
        return n.utc_from_epoch(value / 1000)
    return datetime.fromisoformat(str(value).replace("Z", "")[:19])


def _average_stress(row: dict) -> float | None:
    aggregators = (row.get("allDayStress") or {}).get("aggregatorList", [])
    total = next((a.get("averageStressLevel") for a in aggregators if a.get("type") == "TOTAL"), row.get("averageStressLevel"))
    return n.valid_stress(total)


def _body_battery(row: dict) -> dict:
    stats = (row.get("bodyBattery") or {}).get("bodyBatteryStatList", [])
    values = {s.get("bodyBatteryStatType"): s.get("statsValue") for s in stats}
    values.setdefault("HIGHEST", row.get("bodyBatteryHighestValue"))
    values.setdefault("LOWEST", row.get("bodyBatteryLowestValue"))
    return values


def import_uds(db: Session, rows: list[dict]) -> dict[date, int]:
    """Daily summaries from the export (`UDSFile*.json`) or the live Garmin Connect
    `usersummary` endpoint, which use mostly the same field names.
    Returns day -> tz offset for sleep import."""
    offsets: dict[date, int] = {}
    for row in rows:
        day = _cal_date(row.get("calendarDate"))
        if not day:
            continue
        gmt, local = _parse_ts(row.get("wellnessStartTimeGmt")), _parse_ts(row.get("wellnessStartTimeLocal"))
        if gmt and local:
            offsets[day] = int((local - gmt).total_seconds())
        bb = _body_battery(row)
        n.upsert_daily(
            db,
            day,
            steps=row.get("totalSteps"),
            resting_hr=row.get("restingHeartRate"),
            calories=row.get("totalKilocalories"),
            active_calories=row.get("activeKilocalories"),
            distance_m=row.get("totalDistanceMeters"),
            stress_avg=_average_stress(row),
            body_battery_high=bb.get("HIGHEST"),
            body_battery_low=bb.get("LOWEST"),
            intensity_minutes=n.intensity_minutes(row.get("moderateIntensityMinutes"), row.get("vigorousIntensityMinutes")),
        )
    return offsets


# `activityLevel` in Garmin Connect's sleepLevels.
CONNECT_STAGES = {0: "deep", 1: "light", 2: "rem", 3: "awake"}


def _connect_stages(levels) -> list[list] | None:
    spans = []
    for level in levels or []:
        if not isinstance(level, dict):
            continue
        start, end = _parse_ts(level.get("startGMT")), _parse_ts(level.get("endGMT"))
        stage = CONNECT_STAGES.get(int(level["activityLevel"])) if isinstance(level.get("activityLevel"), (int, float)) else None
        if start and end:
            spans.append((_epoch(start), _epoch(end), stage))
    return n.sleep_stages(spans)


def _epoch(naive_utc: datetime) -> int:
    return int((naive_utc - datetime(1970, 1, 1)).total_seconds())


def import_sleep(db: Session, rows: list[dict], offsets: dict[date, int]) -> None:
    """Sleep from the export (`*sleepData*.json`) or the live `dailySleepData` DTO."""
    for row in rows:
        day = _cal_date(row.get("calendarDate"))
        start, end = _parse_ts(row.get("sleepStartTimestampGMT")), _parse_ts(row.get("sleepEndTimestampGMT"))
        if not day or not start or not end:
            continue
        scores = row.get("sleepScores") or {}
        score = scores.get("overallScore")
        if score is None and isinstance(scores.get("overall"), dict):
            score = scores["overall"].get("value")
        spo2 = row.get("spo2SleepSummary") or {}
        awake = row.get("awakeSleepSeconds") or 0
        n.upsert_sleep(
            db,
            day,
            start_time=start,
            end_time=end,
            tz_offset_s=offsets.get(day),  # None keeps an offset stored earlier
            duration_s=row.get("sleepTimeSeconds") or (end - start).total_seconds() - awake,
            deep_s=row.get("deepSleepSeconds"),
            light_s=row.get("lightSleepSeconds"),
            rem_s=row.get("remSleepSeconds"),
            awake_s=row.get("awakeSleepSeconds"),
            score=score,
            avg_spo2=spo2.get("averageSPO2") or row.get("averageSpO2Value"),
            avg_respiration=row.get("averageRespiration") or row.get("averageRespirationValue"),
            stages=_connect_stages(row.get("sleepLevels")),
        )


def _import_fit_entry(db: Session, zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> int:
    """Import one FIT file of an archive. Returns the number of activities (0 or 1)."""
    try:
        imported = import_fit(db, io.BytesIO(_read_entry(zf, info, MAX_FIT_BYTES)))
        if imported:
            db.commit()
        return int(imported)
    except Exception:
        db.rollback()
        log.warning("skipping unreadable FIT %s", info.filename, exc_info=True)
        return 0


def _json_rows(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> list[dict]:
    try:
        data = json.loads(_read_entry(zf, info, MAX_JSON_BYTES))
    except EntryTooLarge:
        log.warning("skipping %s: too large", info.filename)
        return []
    return [r for r in (data if isinstance(data, list) else [data]) if isinstance(r, dict)]


def _import_nested(db: Session, zf: zipfile.ZipFile, info: zipfile.ZipInfo, stats: dict, depth: int) -> None:
    if depth >= MAX_NESTING:
        log.warning("skipping %s: archives nested too deep", info.filename)
        return
    if info.file_size > MAX_NESTED_BYTES:
        log.warning("skipping %s: too large", info.filename)
        return
    with zf.open(info) as src, tempfile.TemporaryFile() as tmp:
        while chunk := src.read(1024**2):
            tmp.write(chunk)
            if tmp.tell() > MAX_NESTED_BYTES:  # The archive said less than it held.
                log.warning("skipping %s: too large", info.filename)
                return
        tmp.seek(0)
        import_zip(db, tmp, stats, depth + 1)


def import_zip(db: Session, fileobj: IO[bytes], stats: dict | None = None, depth: int = 0) -> dict:
    stats = stats if stats is not None else {"activities": 0, "days": 0, "sleeps": 0}
    uds_rows: list[dict] = []
    sleep_rows: list[dict] = []
    with zipfile.ZipFile(fileobj) as zf:
        for info in zf.infolist():
            name = PurePosixPath(info.filename).name.lower()
            if info.is_dir() or name.startswith("."):
                continue
            if name.endswith(".fit"):
                stats["activities"] += _import_fit_entry(db, zf, info)
            elif name.endswith(".zip"):
                _import_nested(db, zf, info, stats, depth)
            elif name.endswith(".json") and "udsfile" in name:
                uds_rows += _json_rows(zf, info)
            elif name.endswith(".json") and "sleepdata" in name:
                sleep_rows += _json_rows(zf, info)
    offsets = import_uds(db, uds_rows)
    import_sleep(db, sleep_rows, offsets)
    db.commit()
    stats["days"] += len(offsets) or len(uds_rows)
    stats["sleeps"] += len(sleep_rows)
    return stats


def import_file(db: Session, path: str) -> dict:
    with open(path, "rb") as fh:
        if path.lower().endswith(".zip"):
            return import_zip(db, fh)
        ok = import_fit(db, fh)
        db.commit()
        return {"activities": int(ok), "days": 0, "sleeps": 0}
