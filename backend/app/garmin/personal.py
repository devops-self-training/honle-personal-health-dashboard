"""Sync with the Garmin Connect Personal API (official, read-only, per-user API key).

Create a key in Garmin Connect (web) under the Personal API settings, then
paste it in Settings. The key is stored encrypted. Each sync exchanges it for a
short-lived bearer token (about 24 h) and pulls data for a date range.

Docs: https://developer.garmin.com/gc-developer-program/personal/personal-api
Response field names below were checked against live responses (Dec 2026).
"""

import base64
import io
import json
import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.crypto import decrypt, encrypt
from app.db import open_session
from app.garmin.oauth import get_account
from app.ingest import normalize as n
from app.ingest.fit import import_sleep, import_zip
from app.models import Activity, Job

log = logging.getLogger(__name__)

BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
DEFAULT_FIRST_SYNC_DAYS = 30
MAX_SYNC_DAYS = 3650
# A failed day is retried on every sync while it is this recent; an older one gets one more try.
RETRY_RECENT_DAYS = 7
RANGE_CHUNK_DAYS = 28
ACTIVITY_PAGE = 100
# Garmin rate-limits the Personal API (HTTP 429). Pace requests and back off on 429.
REQUEST_PAUSE_S = 1.0
RATE_LIMIT_RETRIES = 5
RATE_LIMIT_BACKOFF_S = 30.0
RATE_LIMIT_MAX_WAIT_S = 300.0
# Garmin's gateway sometimes times out (502/503/504), often on today's HRV. Retry a few times.
SERVER_ERROR_STATUSES = (500, 502, 503, 504)
SERVER_RETRIES = 3
SERVER_BACKOFF_S = 5.0


class PersonalApiError(Exception):
    pass


class RateLimited(PersonalApiError):
    pass


@dataclass
class _Tries:
    """What one request has already tried."""

    failed: int = 0
    limited: int = 0
    reauthed: bool = False


class PersonalApi:
    """Minimal client: exchange the API key for a bearer token, then GET JSON."""

    def __init__(self, api_key: str, base_url: str = BASE_URL, transport: httpx.BaseTransport | None = None, pause: float = REQUEST_PAUSE_S):
        self.api_key = api_key.strip()
        self.pause = pause
        # Called with the wait in seconds before sleeping on HTTP 429 (to show it in the UI).
        self.on_rate_limit: Callable[[float], None] | None = None
        self.http = httpx.Client(base_url=base_url, timeout=60, transport=transport)
        self.bearer: str | None = None

    def close(self) -> None:
        self.http.close()

    def authenticate(self) -> str:
        resp = self.http.post(TOKEN_PATH, headers={"Authorization": f"ApiKey {self.api_key}", "Accept": "*/*"})
        if resp.status_code in (401, 403):
            raise PersonalApiError("Garmin rejected the API key. It may be expired or revoked; create a new one in Garmin Connect.")
        resp.raise_for_status()
        # The body is the raw JWT, not JSON.
        self.bearer = resp.text.strip().strip('"')
        return self.bearer

    def _wait_s(self, resp: httpx.Response, attempt: int) -> float:
        try:
            retry_after = float(resp.headers.get("retry-after", ""))
        except ValueError:
            retry_after = 0
        return min(max(retry_after, RATE_LIMIT_BACKOFF_S * 2**attempt), RATE_LIMIT_MAX_WAIT_S)

    def _server_backoff(self, path: str, reason: object, tries: _Tries) -> None:
        tries.failed += 1
        log.warning("Garmin request to %s failed (%s); retry %d/%d", path, reason, tries.failed, SERVER_RETRIES)
        time.sleep(SERVER_BACKOFF_S * 2 ** (tries.failed - 1))

    def _send(self, path: str, params: dict | None, accept: str, tries: _Tries) -> httpx.Response | None:
        """One attempt. None means the network failed and the request should be sent again."""
        try:
            return self.http.get(path, params=params, headers={"Authorization": f"Bearer {self.bearer}", "Accept": accept})
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            if tries.failed >= SERVER_RETRIES:
                raise
            self._server_backoff(path, exc, tries)
            return None

    def _wait_for_rate_limit(self, path: str, resp: httpx.Response, tries: _Tries) -> None:
        if tries.limited >= RATE_LIMIT_RETRIES:
            raise RateLimited("Garmin rate limit (HTTP 429) did not clear after several retries")
        wait = self._wait_s(resp, tries.limited)
        tries.limited += 1
        log.warning("Garmin rate limit on %s; waiting %.0f s (retry %d/%d)", path, wait, tries.limited, RATE_LIMIT_RETRIES)
        if self.on_rate_limit:
            self.on_rate_limit(wait)
        time.sleep(wait)

    def _should_retry(self, path: str, resp: httpx.Response, tries: _Tries) -> bool:
        """Wait or sign in again if that can fix the answer. False means the answer is final."""
        if resp.status_code in SERVER_ERROR_STATUSES and tries.failed < SERVER_RETRIES:
            self._server_backoff(path, f"HTTP {resp.status_code}", tries)
            return True
        if resp.status_code == 401 and not tries.reauthed:
            self.authenticate()  # Token expired mid-sync.
            tries.reauthed = True
            return True
        if resp.status_code == 429:
            self._wait_for_rate_limit(path, resp, tries)
            return True
        return False

    def get(self, path: str, params: dict | None = None, accept: str = "application/json") -> Any:
        if not self.bearer:
            self.authenticate()
        tries = _Tries()
        resp = self._send(path, params, accept, tries)
        while resp is None or self._should_retry(path, resp, tries):
            resp = self._send(path, params, accept, tries)
        if resp.status_code in (204, 404):
            return None
        resp.raise_for_status()
        time.sleep(self.pause)
        if accept != "application/json":
            return resp.content
        return resp.json() if resp.content else None


def token_expiry(jwt: str) -> datetime | None:
    try:
        payload = jwt.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return n.utc_from_epoch(claims["exp"])
    except (IndexError, KeyError, ValueError):
        return None


# --- key storage ---


def stored_key(db: Session) -> str | None:
    """The key of the session's user. There is no shared fallback: it would sync someone else's data."""
    encrypted = get_account(db).personal_token_enc
    return decrypt(encrypted) if encrypted else None


def save_key(db: Session, api_key: str) -> None:
    get_account(db).personal_token_enc = encrypt(api_key.strip())
    db.commit()


# --- mapping helpers ---


def _iso_local_offset(gmt: str | None, local: str | None) -> int | None:
    """Offset in seconds from a pair like '2026-12-06T17:00:00.0' / '2026-12-07T00:00:00.0'."""
    if not gmt or not local:
        return None
    parse = lambda s: datetime.fromisoformat(s.replace(" ", "T")[:19])  # noqa: E731
    return int((parse(local) - parse(gmt)).total_seconds())


def _chunks(start: date, end: date, size: int = RANGE_CHUNK_DAYS) -> Iterator[tuple[date, date]]:
    cur = start
    while cur <= end:
        stop = min(cur + timedelta(days=size - 1), end)
        yield cur, stop
        cur = stop + timedelta(days=1)


def _g(d: dict | None, *path: str):
    for key in path:
        if not isinstance(d, dict):
            return None
        d = d.get(key)
    return d


def map_daily_summary(db: Session, s: dict) -> tuple[date, int] | None:
    cal = s.get("calendarDate")
    if not cal:
        return None
    day = date.fromisoformat(cal)
    chrono = s.get("wellnessChronology") or {}
    offset = _iso_local_offset(chrono.get("startTimestampGmt"), chrono.get("startTimestampLocal")) or 0
    moderate, vigorous = _g(s, "intensityMinutes", "moderate"), _g(s, "intensityMinutes", "vigorous")
    stress = _g(s, "stress", "avgLevel")
    n.upsert_daily(
        db,
        day,
        steps=_g(s, "movement", "steps", "value"),
        distance_m=_g(s, "movement", "steps", "distanceInMeters"),
        resting_hr=_g(s, "heartRate", "restingValue"),
        calories=_g(s, "calories", "burnedTotal"),
        active_calories=_g(s, "calories", "burnedActive"),
        stress_avg=n.valid_stress(stress),
        body_battery_high=_g(s, "bodyBattery", "maxValue"),
        body_battery_low=_g(s, "bodyBattery", "minValue"),
        intensity_minutes=n.intensity_minutes(moderate, vigorous),
    )
    return day, offset


def map_heart_rate(db: Session, hr: dict) -> None:
    offset = _iso_local_offset(hr.get("startTimestampGMT"), hr.get("startTimestampLocal")) or 0
    samples = []
    for pair in hr.get("heartRateValues") or []:
        if isinstance(pair, list) and len(pair) >= 2 and pair[0] is not None and pair[1] is not None:
            samples.append((n.utc_from_epoch(pair[0] / 1000) + timedelta(seconds=offset), pair[1]))
    n.set_hr_hourly(db, samples)


def map_sleep(db: Session, sleep: dict) -> None:
    if isinstance(sleep.get("dailySleepDTO"), dict):  # The wrapped form carries the stage timeline beside the summary.
        sleep = {**sleep["dailySleepDTO"], "sleepLevels": sleep.get("sleepLevels")}
    if not sleep.get("sleepStartTimestampGMT") or not sleep.get("calendarDate"):
        return
    day = date.fromisoformat(sleep["calendarDate"])
    local, gmt = sleep.get("sleepStartTimestampLocal"), sleep["sleepStartTimestampGMT"]
    offsets = {day: round((local - gmt) / 1000)} if isinstance(local, (int, float)) else {}
    import_sleep(db, [sleep], offsets)


def map_hrv(db: Session, data: dict) -> None:
    s = data.get("hrvSummary") or {}
    if s.get("calendarDate"):
        n.upsert_hrv(db, date.fromisoformat(s["calendarDate"]), last_night_avg=s.get("lastNightAvg"), last_night_5min_high=s.get("lastNight5MinHigh"), status=s.get("status"))


def map_vo2(db: Session, items: list | None) -> None:
    for item in items or []:
        g = (item or {}).get("generic") or {}
        if g.get("calendarDate"):
            n.upsert_user_metrics(db, date.fromisoformat(g["calendarDate"][:10]), vo2max=g.get("vo2MaxPreciseValue") or g.get("vo2MaxValue"))


def map_weight(db: Session, data: dict | None) -> None:
    for summary in (data or {}).get("dailyWeightSummaries") or []:
        for w in summary.get("allWeightMetrics") or [summary.get("latestWeight") or {}]:
            ts = w.get("timestampGMT") or w.get("date")
            if not ts or not w.get("weight"):
                continue
            n.upsert_body_comp(
                db,
                n.utc_from_epoch(ts / 1000),
                weight_kg=w["weight"] / 1000,
                bmi=w.get("bmi"),
                body_fat_pct=w.get("bodyFat"),
                muscle_mass_kg=w["muscleMass"] / 1000 if w.get("muscleMass") else None,
            )


def _parse_space_ts(value: str | None) -> datetime | None:
    """Activity list times look like '2026-12-13 10:38:46'."""
    return datetime.fromisoformat(value.replace("T", " ")[:19]) if value else None


# --- sync ---


def _import_activity_file(db: Session, api: PersonalApi, activity_id: int) -> None:
    """Download and import the original FIT file. Without it the activity keeps only its summary."""
    try:
        raw = api.get(f"/download-service/files/activity/{activity_id}", accept="application/zip, application/x-zip-compressed, application/octet-stream")
        if raw:
            import_zip(db, io.BytesIO(raw))
    except PersonalApiError:  # Rate limit or rejected key: the next request would fail too.
        db.rollback()
        raise
    except Exception:
        db.rollback()
        log.warning("FIT download failed for activity %s; storing summary only", activity_id, exc_info=True)


def _sync_activity(db: Session, api: PersonalApi, item: dict) -> bool:
    start_utc = _parse_space_ts(item.get("startTimeGMT"))
    if not start_utc:
        return False
    existing = db.query(Activity).filter(Activity.start_time == start_utc).one_or_none()
    if existing is None or not existing.samples:
        _import_activity_file(db, api, item.get("activityId"))
    local = _parse_space_ts(item.get("startTimeLocal"))
    n.upsert_activity(
        db,
        start_utc,
        garmin_activity_id=item.get("activityId"),
        name=item.get("activityName"),
        activity_type=(_g(item, "activityType", "typeKey") or "other").lower(),
        tz_offset_s=int((local - start_utc).total_seconds()) if local else None,
        duration_s=item.get("duration"),
        distance_m=item.get("distance"),
        elevation_gain_m=item.get("elevationGain"),
        avg_hr=item.get("averageHR"),
        max_hr=item.get("maxHR"),
        avg_speed_mps=item.get("averageSpeed"),
        calories=item.get("calories"),
        training_effect=item.get("aerobicTrainingEffect"),
    )
    db.commit()
    return True


def sync_activities(db: Session, api: PersonalApi, start: date, end: date) -> int:
    count, offset = 0, 0
    while True:
        page = api.get(
            "/activitylist-service/activities/search/activities",
            {"start": offset, "limit": ACTIVITY_PAGE, "startDate": start.isoformat(), "endDate": end.isoformat()},
        ) or []
        count += sum(_sync_activity(db, api, item) for item in page)
        if len(page) < ACTIVITY_PAGE:
            return count
        offset += ACTIVITY_PAGE


class SyncStopped(PersonalApiError):
    """A sync that stopped part-way; `done_through` is the last day tried before the stop."""

    def __init__(self, message: str, done_through: date | None, failed_days: list[str]):
        super().__init__(message)
        self.done_through = done_through
        self.failed_days = failed_days


class _Progress:
    """Shows the current step on the job, if there is one."""

    def __init__(self, db: Session, job: Job | None):
        self.db, self.job, self.text = db, job, ""

    def step(self, text: str, pct: float) -> None:
        self.text = text
        if self.job:
            self.job.detail, self.job.progress = text, round(pct, 1)
            self.db.commit()

    def waiting(self, seconds: float) -> None:
        if self.job:
            self.job.detail = f"Garmin rate limit: waiting {seconds:.0f} s, then continuing ({self.text})"
            self.db.commit()


def _sync_ranges(db: Session, api: PersonalApi, start: date, end: date, progress: _Progress) -> None:
    """Endpoints that return many days per request."""
    chunks = list(_chunks(start, end))
    for ci, (a, b) in enumerate(chunks):
        progress.step(f"daily summaries {a}..{b}", 10 + 10 * ci / len(chunks))
        data = api.get("/usersummary-service/v2/dailysummaries", {"startDate": a.isoformat(), "endDate": b.isoformat()}) or {}
        for s in data.get("data") or []:
            map_daily_summary(db, s)
        map_vo2(db, api.get(f"/metrics-service/metrics/maxmet/daily/{a}/{b}"))
        map_weight(db, api.get(f"/weight-service/weight/range/{a}/{b}", {"includeAll": "true"}))
        db.commit()

    fitness = api.get(f"/fitnessage-service/fitnessage/v2/{end}") or {}
    if fitness.get("fitnessAge") is not None:
        n.upsert_user_metrics(db, end, fitness_age=round(fitness["fitnessAge"], 1))
        db.commit()


def _sync_day(db: Session, api: PersonalApi, day: date, failed: list[str]) -> None:
    """Heart rate, sleep and HRV of one day. Adds the day to `failed` if any of them failed."""
    steps = [
        ("heart rate", map_heart_rate, "/wellness-service/wellness/dailyHeartRate", {"date": day.isoformat()}),
        ("sleep", map_sleep, "/sleep-service/sleep/dailySleep", {"date": day.isoformat()}),
        ("HRV", map_hrv, f"/hrv-service/hrv/{day}", None),
    ]
    # Save each endpoint on its own, so one failing (for example an HRV 504) keeps the others.
    for name, mapper, path, params in steps:
        try:
            mapper(db, api.get(path, params) or {})
            db.commit()
        except PersonalApiError:
            db.rollback()
            raise
        except Exception as exc:
            db.rollback()
            log.warning("sync of %s failed for %s: %s", name, day, exc, exc_info=not isinstance(exc, httpx.HTTPError))
            if day.isoformat() not in failed:
                failed.append(day.isoformat())


def sync(db: Session, api: PersonalApi, start: date, end: date, job: Job | None = None) -> dict:
    """Pull [start, end].

    Order: activities and range endpoints first (few requests), then the per-day
    loop oldest to newest (3 requests per day). If Garmin stops us part-way, every
    day before the failure is saved, so the rest is exactly "the last N days".
    """
    progress = _Progress(db, job)
    if job:
        api.on_rate_limit = progress.waiting

    progress.step("activities", 0)
    activities = sync_activities(db, api, start, end)
    _sync_ranges(db, api, start, end, progress)

    days = (end - start).days + 1
    failed: list[str] = []
    for i in range(days):
        day = start + timedelta(days=i)
        try:
            _sync_day(db, api, day, failed)
        except RateLimited as exc:
            raise SyncStopped(str(exc), day - timedelta(days=1) if i else None, failed) from exc
        progress.step(f"heart rate / sleep / HRV: day {i + 1}/{days} ({day})", 20 + 80 * (i + 1) / days)

    return {"days": days, "failed_days": failed, "activities": activities}


def next_sync_marker(old: date | None, start: date, reached: date, failed_days: list[str], today: date) -> date:
    """The new `personal_last_sync`: the first day that may still be incomplete.

    `reached` is where the sync that began at `start` got to: today, or the day it stopped on.
    """
    if old and start > old:
        return old  # Days between the marker and `start` were never pulled.
    recent = today - timedelta(days=RETRY_RECENT_DAYS)
    failed = [date.fromisoformat(d) for d in failed_days]
    # Days up to the old marker were tried before; drop old ones so they cannot hold the marker back forever.
    retry = [d for d in failed if old is None or d > old or d > recent]
    return min([max(reached, old or reached), *retry])


def _start_day(last_sync: date | None, days: int | None, end: date) -> date:
    if days:
        return end - timedelta(days=days - 1)
    if last_sync:
        return last_sync - timedelta(days=1)  # Re-pull the last day: it was partial.
    return end - timedelta(days=DEFAULT_FIRST_SYNC_DAYS - 1)


def _done_detail(stats: dict, old: date | None, start: date, end: date) -> str:
    failed = f", {len(stats['failed_days'])} days failed" if stats["failed_days"] else ""
    detail = f"{start} to {end}: {stats['days']} days, {stats['activities']} activities{failed}"
    if old and start > old:
        detail += f". Days from {old} to {start - timedelta(days=1)} may be missing; leave Days back empty and sync again to get them"
    return detail


def _record_stop(db: Session, exc: SyncStopped, start: date, end: date) -> str:
    """Move the sync marker to where the sync stopped. Returns the text for the job."""
    if not exc.done_through:
        return "Garmin rate limit before any day was saved. Wait about an hour and try again, or use fewer Days back."
    account = get_account(db)
    account.personal_last_sync = next_sync_marker(
        account.personal_last_sync, start, exc.done_through + timedelta(days=1), exc.failed_days, end
    )
    return (
        f"Garmin rate limit. Data up to {exc.done_through} is saved. "
        f"Wait about an hour, then Sync now with Days back = {(end - exc.done_through).days} to finish."
    )


def _error_detail(exc: Exception) -> str:
    if isinstance(exc, RateLimited):
        return "Garmin rate limit. Wait about an hour and try again, or use fewer Days back."
    return (str(exc) if isinstance(exc, PersonalApiError) else f"{type(exc).__name__}: {exc}")[:2000]


def run_sync_job(job_id: int, user_id: int, days: int | None) -> None:
    db = open_session(user_id)
    job = db.get(Job, job_id)
    api = None
    try:
        job.status = "running"
        db.commit()
        key = stored_key(db)
        if not key:
            raise PersonalApiError("No Garmin Personal API key saved")
        account = get_account(db)
        end = date.today()
        start = _start_day(account.personal_last_sync, days, end)

        api = PersonalApi(key)
        stats = sync(db, api, start, end, job)
        old = account.personal_last_sync
        # Next incremental sync starts the day before this, so it retries failed days.
        account.personal_last_sync = next_sync_marker(old, start, end, stats["failed_days"], end)
        job.status, job.progress = "done", 100
        job.detail = _done_detail(stats, old, start, end)
    except SyncStopped as exc:
        db.rollback()
        log.warning("personal sync stopped by rate limit: %s", exc)
        job = db.get(Job, job_id)
        job.status, job.detail = "error", _record_stop(db, exc, start, end)
    except Exception as exc:
        db.rollback()
        log.exception("personal sync failed")
        job = db.get(Job, job_id)
        job.status, job.detail = "error", _error_detail(exc)
    finally:
        if api:
            api.close()
        db.commit()
        db.close()
