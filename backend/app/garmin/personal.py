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
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crypto import decrypt, encrypt
from app.db import SessionLocal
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


class PersonalApi:
    """Minimal client: exchange the API key for a bearer token, then GET JSON."""

    def __init__(self, api_key: str, base_url: str = BASE_URL, transport: httpx.BaseTransport | None = None, pause: float = REQUEST_PAUSE_S):
        self.api_key = api_key.strip()
        self.pause = pause
        # Called with the wait in seconds before sleeping on HTTP 429 (to show it in the UI).
        self.on_rate_limit: Callable[[float], None] | None3= None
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

    def get(self, path: str, params: dict | None = None, accept: str = "application/json") -> Any:
        if not self.bearer:
            self.authenticate()
        reauthed, limited, failed = False, 0, 0
        while True:
            try:
                resp = self.http.get(path, params=params, headers={"Authorization": f"Bearer {self.bearer}", "Accept": accept})
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                if failed >= SERVER_RETRIES:
                    raise
                failed += 1
                log.warning("Garmin request to %s failed (%s); retry %d/%d", path, exc, failed, SERVER_RETRIES)
                time.sleep(SERVER_BACKOFF_S * 2 ** (failed - 1))
                continue
            if resp.status_code in SERVER_ERROR_STATUSES and failed < SERVER_RETRIES:
                failed += 1
                log.warning("Garmin returned %d on %s; retry %d/%d", resp.status_code, path, failed, SERVER_RETRIES)
                time.sleep(SERVER_BACKOFF_S * 2 ** (failed - 1))
                continue
            if resp.status_code == 401 and not reauthed:
                self.authenticate()  # Token expired mid-sync.
                reauthed = True
                continue
            if resp.status_code == 429:
                if limited >= RATE_LIMIT_RETRIES:
                    raise RateLimited("Garmin rate limit (HTTP 429) did not clear after several retries")
                wait = self._wait_s(resp, limited)
                log.warning("Garmin rate limit on %s; waiting %.0f s (retry %d/%d)", path, wait, limited + 1, RATE_LIMIT_RETRIES)
                if self.on_rate_limit:
                    self.on_rate_limit(wait)
                time.sleep(wait)
                limited += 1
                continue
            break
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
    account = get_account(db)
    if account.personal_token_enc:
        return decrypt(account.personal_token_enc)
    return get_settings().garmin_personal_api_key or None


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
        stress_avg=stress if stress is not None and stress >= 0 else None,
        body_battery_high=_g(s, "bodyBattery", "maxValue"),
        body_battery_low=_g(s, "bodyBattery", "minValue"),
        intensity_minutes=(moderate or 0) + 2 * (vigorous or 0) if moderate is not None or vigorous is not None else None,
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


def sync_activities(db: Session, api: PersonalApi, start: date, end: date) -> int:
    count, offset = 0, 0
    while True:
        page = api.get(
            "/activitylist-service/activities/search/activities",
            {"start": offset, "limit": ACTIVITY_PAGE, "startDate": start.isoformat(), "endDate": end.isoformat()},
        ) or []
        for item in page:
            start_utc = _parse_space_ts(item.get("startTimeGMT"))
            if not start_utc:
                continue
            existing = db.query(Activity).filter(Activity.start_time == start_utc).one_or_none()
            if existing is None or not existing.samples:
                try:
                    raw = api.get(f"/download-service/files/activity/{item['activityId']}", accept="application/zip, application/x-zip-compressed, application/octet-stream")
                    if raw:
                        import_zip(db, io.BytesIO(raw))
                except PersonalApiError:  # Rate limit or rejected key: the next request would fail too.
                    db.rollback()
                    raise
                except Exception:
                    db.rollback()
                    log.warning("FIT download failed for activity %s; storing summary only", item.get("activityId"), exc_info=True)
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
            count += 1
        if len(page) < ACTIVITY_PAGE:
            return count
        offset += ACTIVITY_PAGE


class SyncStopped(PersonalApiError):
    """A sync that stopped part-way; `done_through` is the last day tried before the stop."""

    def __init__(self, message: str, done_through: date | None, failed_days: list[str]):
        super().__init__(message)
        self.done_through = done_through
        self.failed_days = failed_days


def sync(db: Session, api: PersonalApi, start: date, end: date, job: Job | None = None) -> dict:
    """Pull [start, end].

    Order: activities and range endpoints first (few requests), then the per-day
    loop oldest to newest (3 requests per day). If Garmin stops us part-way, every
    day before the failure is saved, so the rest is exactly "the last N days".
    """

    def progress(text: str, pct: float) -> None:
        if job:
            job.detail, job.progress = text, round(pct, 1)
            db.commit()

    if job:
        current = {"text": ""}

        def waiting(seconds: float) -> None:
            job.detail = f"Garmin rate limit: waiting {seconds:.0f} s, then continuing ({current['text']})"
            db.commit()

        api.on_rate_limit = waiting
        _progress = progress

        def progress(text: str, pct: float) -> None:  # noqa: F811 - remember the step for the wait message
            current["text"] = text
            _progress(text, pct)

    progress("activities", 0)
    activities = sync_activities(db, api, start, end)

    chunks = list(_chunks(start, end))
    for ci, (a, b) in enumerate(chunks):
        progress(f"daily summaries {a}..{b}", 10 + 10 * ci / len(chunks))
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

    days = (end - start).days + 1
    failed: list[str] = []
    for i in range(days):
        day = start + timedelta(days=i)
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
            except RateLimited as exc:
                db.rollback()
                raise SyncStopped(str(exc), day - timedelta(days=1) if i else None, failed) from exc
            except PersonalApiError:
                db.rollback()
                raise
            except Exception as exc:
                db.rollback()
                log.warning("sync of %s failed for %s: %s", name, day, exc, exc_info=not isinstance(exc, httpx.HTTPError))
                if day.isoformat() not in failed:
                    failed.append(day.isoformat())
        progress(f"heart rate / sleep / HRV: day {i + 1}/{days} ({day})", 20 + 80 * (i + 1) / days)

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


def run_sync_job(job_id: int, days: int | None) -> None:
    db = SessionLocal()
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
        if days:
            start = end - timedelta(days=days - 1)
        elif account.personal_last_sync:
            start = account.personal_last_sync - timedelta(days=1)  # Re-pull the last day: it was partial.
        else:
            start = end - timedelta(days=DEFAULT_FIRST_SYNC_DAYS - 1)

        api = PersonalApi(key)
        stats = sync(db, api, start, end, job)
        old = account.personal_last_sync
        # Next incremental sync starts the day before this, so it retries failed days.
        account.personal_last_sync = next_sync_marker(old, start, end, stats["failed_days"], end)
        job.status, job.progress = "done", 100
        failed = f", {len(stats['failed_days'])} days failed" if stats["failed_days"] else ""
        job.detail = f"{start} to {end}: {stats['days']} days, {stats['activities']} activities{failed}"
        if old and start > old:
            job.detail += f". Days from {old} to {start - timedelta(days=1)} may be missing; leave Days back empty and sync again to get them"
    except SyncStopped as exc:
        db.rollback()
        log.warning("personal sync stopped by rate limit: %s", exc)
        job = db.get(Job, job_id)
        if exc.done_through:
            account = get_account(db)
            account.personal_last_sync = next_sync_marker(
                account.personal_last_sync, start, exc.done_through + timedelta(days=1), exc.failed_days, end
            )
            remaining = (end - exc.done_through).days
            job.detail = (
                f"Garmin rate limit. Data up to {exc.done_through} is saved. "
                f"Wait about an hour, then Sync now with Days back = {remaining} to finish."
            )
        else:
            job.detail = "Garmin rate limit before any day was saved. Wait about an hour and try again, or use fewer Days back."
        job.status = "error"
    except Exception as exc:
        db.rollback()
        log.exception("personal sync failed")
        job = db.get(Job, job_id)
        if isinstance(exc, RateLimited):
            job.detail = "Garmin rate limit. Wait about an hour and try again, or use fewer Days back."
        else:
            job.detail = (str(exc) if isinstance(exc, PersonalApiError) else f"{type(exc).__name__}: {exc}")[:2000]
        job.status = "error"
    finally:
        if api:
            api.close()
        db.commit()
        db.close()
