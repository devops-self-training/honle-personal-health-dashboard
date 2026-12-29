"""Garmin push/ping webhook receiver.

Register one URL per summary type in the Garmin developer portal:
    https://<domain>/garmin/push/<WEBHOOK_SECRET>/<summaryType>

The body is stored raw first and a 200 returned immediately; normalising runs
in a background task so Garmin never waits on our database work.
"""

import hmac
import logging
from collections import defaultdict
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.db import system_session, user_session
from app.garmin import oauth
from app.garmin.mapping import HANDLERS, IGNORED
from app.models import GarminAccount, RawPayload

log = logging.getLogger(__name__)
router = APIRouter()

ACCOUNT_EVENTS = ("deregistrations", "userPermissionsChange")


def _items(body: dict, summary_type: str) -> list[dict]:
    """Payloads are `{"<summaryType>": [items...]}`; fall back to the first list found."""
    items = body.get(summary_type)
    if items is None:
        items = next((v for v in body.values() if isinstance(v, list)), [])
    return [i for i in items if isinstance(i, dict)]


def _by_garmin_user(items: list[dict]) -> dict[str, list[dict]]:
    """Garmin can send items of several users in one request."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        groups[str(item.get("userId"))].append(item)
    return groups


def _owner_of(db: Session, garmin_user_id: str) -> int | None:
    """Our user who connected this Garmin account. `db` is a system session."""
    return db.query(GarminAccount.user_id).filter(GarminAccount.garmin_user_id == garmin_user_id).scalar()


def _apply_account_event(db: Session, summary_type: str, item: dict) -> None:
    account = oauth.get_account(db)
    if summary_type == "deregistrations":
        account.connected = False
        account.access_token_enc = account.refresh_token_enc = None
    elif summary_type == "userPermissionsChange":
        account.permissions = item.get("permissions")


def _fetch_items(db: Session, item: dict, summary_type: str) -> list[dict]:
    """The item itself, or in ping mode the data behind its callback URL."""
    if "callbackURL" not in item:
        return [item]
    url = str(item["callbackURL"])
    # The request carries the Garmin token, so it may only go to Garmin's API.
    allowed = urlsplit(get_settings().garmin_api_base).hostname
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != allowed or parts.port not in (None, 443) or parts.username or parts.password:
        raise ValueError(f"callbackURL is not on {allowed}")
    resp = httpx.get(url, headers={"Authorization": f"Bearer {oauth.access_token(db)}"}, timeout=60)
    resp.raise_for_status()
    fetched = resp.json()
    return fetched if isinstance(fetched, list) else _items(fetched, summary_type)


def _apply(user_id: int, summary_type: str, items: list[dict]) -> None:
    """Store one user's items, in a session that can only write that user's rows."""
    handler = HANDLERS.get(summary_type)
    with user_session(user_id) as db:
        for item in items:
            if summary_type in ACCOUNT_EVENTS:
                _apply_account_event(db, summary_type, item)
            elif handler:
                for data in _fetch_items(db, item, summary_type):
                    handler(db, data)
        db.commit()


def process_payload(raw_id: int) -> None:
    with system_session() as db:
        raw = db.get(RawPayload, raw_id)
        if raw is None:  # Its user was deleted meanwhile.
            return
        groups = {garmin_id: (_owner_of(db, garmin_id), items) for garmin_id, items in _by_garmin_user(_items(raw.body, raw.summary_type)).items()}
        db.commit()  # Ends the read, so the user sessions below can write.
        try:
            for garmin_id, (user_id, items) in groups.items():
                if user_id is None:
                    log.warning("ignoring %s items for unknown userId %s", raw.summary_type, garmin_id)
                    continue
                raw.user_id = user_id
                _apply(user_id, raw.summary_type, items)
            raw.processed = True
        except Exception as exc:  # Keep the raw row; mark the error for replay.
            log.exception("failed to process payload %s", raw_id)
            raw.error = repr(exc)[:2000]
        db.commit()


def _store(summary_type: str, body: dict) -> list[int]:
    """Keep the raw payload, one row per user, so deleting a user also deletes their payloads."""
    with system_session() as db:
        rows = [
            RawPayload(summary_type=summary_type, body={summary_type: items}, user_id=_owner_of(db, garmin_id))
            for garmin_id, items in _by_garmin_user(_items(body, summary_type)).items()
        ]
        db.add_all(rows)
        db.commit()
        return [r.id for r in rows]


@router.post("/garmin/push/{secret}/{summary_type}")
async def receive(secret: str, summary_type: str, request: Request, background: BackgroundTasks):
    expected = get_settings().webhook_secret
    if not expected or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise HTTPException(status_code=404)
    known = set(HANDLERS) | IGNORED | set(ACCOUNT_EVENTS)
    if summary_type not in known:
        raise HTTPException(status_code=404)
    body = await request.json()
    if summary_type in IGNORED:
        return {"ok": True}
    for raw_id in await run_in_threadpool(_store, summary_type, body):
        background.add_task(process_payload, raw_id)
    return {"ok": True}
