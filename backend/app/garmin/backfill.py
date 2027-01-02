"""Request historical data from Garmin.

Backfill calls are asynchronous on Garmin's side: each request returns 202 and
the data later arrives through the normal push webhooks. Garmin limits each
request to a 90-day window, so history is requested window by window.
"""

import logging
import time
from datetime import UTC, datetime, timedelta

import httpx

from app.config import get_settings
from app.db import open_session
from app.garmin import oauth
from app.i18n import tr, use_lang
from app.models import Job

log = logging.getLogger(__name__)

BACKFILL_TYPES = ["dailies", "sleeps", "stressDetails", "hrv", "bodyComps", "userMetrics", "activities", "activityDetails"]
WINDOW = timedelta(days=90)


def windows(days: int, now: datetime | None = None) -> list[tuple[int, int]]:
    """(start, end) epoch-second pairs covering the last `days`, newest first."""
    end = now or datetime.now(UTC)
    oldest = end - timedelta(days=days)
    out = []
    while end > oldest:
        start = max(end - WINDOW, oldest)
        out.append((int(start.timestamp()), int(end.timestamp())))
        end = start
    return out


def run_backfill(job_id: int, user_id: int, days: int, lang: str = "en") -> None:
    with use_lang(lang):
        _backfill(job_id, user_id, days)


def _backfill(job_id: int, user_id: int, days: int) -> None:
    s = get_settings()
    db = open_session(user_id)
    job = db.get(Job, job_id)
    try:
        job.status = "running"
        db.commit()
        spans = windows(days)
        total, done = len(spans) * len(BACKFILL_TYPES), 0
        for start, end in spans:
            for summary_type in BACKFILL_TYPES:
                resp = httpx.get(
                    f"{s.garmin_api_base}/wellness-api/rest/backfill/{summary_type}",
                    params={"summaryStartTimeInSeconds": start, "summaryEndTimeInSeconds": end},
                    headers={"Authorization": f"Bearer {oauth.access_token(db)}"},
                    timeout=30,
                )
                # 409 = this window was already requested before; safe to skip.
                if resp.status_code not in (200, 202, 409):
                    log.warning("backfill %s %s-%s: %s %s", summary_type, start, end, resp.status_code, resp.text[:200])
                done += 1
                job.detail = tr("job.backfill_progress", done=done, total=total)
                db.commit()
                time.sleep(1)  # Stay well under Garmin rate limits.
        job.status = "done"
    except Exception as exc:
        log.exception("backfill failed")
        job.status, job.detail = "error", repr(exc)[:2000]
    finally:
        db.commit()
        db.close()
