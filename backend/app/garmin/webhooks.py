"""Garmin push/ping webhook receiver.

Register one URL per summary type in the Garmin developer portal:
    https://<domain>/garmin/push/<WEBHOOK_SECRET>/<summaryType>

The body is stored raw first and a 200 returned immediately; normalising runs
in a background task so Garmin never waits on our database work.
"""

import hmac
import logging

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.garmin import oauth
from app.garmin.mapping import HANDLERS, IGNORED
from app.models import RawPayload

log = logging.getLogger(__name__)
router = APIRouter()


def _items(body: dict, summary_type: str) -> list[dict]:
    """Payloads are `{"<summaryType>": [items...]}`; fall back to the first list found."""
    items = body.get(summary_type)
    if items is None:
        items = next((v for v in body.values() if isinstance(v, list)), [])
    return [i for i in items if isinstance(i, dict)]


def _apply_account_events(db: Session, summary_type: str, items: list[dict]) -> None:
    account = oauth.get_account(db)
    for item in items:
        if str(item.get("userId")) != account.garmin_user_id:
            continue
        if summary_type == "deregistrations":
            account.connected = False
            account.access_token_enc = account.refresh_token_enc = None
        elif summary_type == "userPermissionsChange":
            account.permissions = item.get("permissions")


def process_payload(raw_id: int) -> None:
    db = SessionLocal()
    try:
        raw = db.get(RawPayload, raw_id)
        summary_type = raw.summary_type
        items = _items(raw.body, summary_type)
        account = oauth.get_account(db)

        if summary_type in ("deregistrations", "userPermissionsChange"):
            _apply_account_events(db, summary_type, items)
        else:
            handler = HANDLERS.get(summary_type)
            for item in items:
                # Drop data for any user other than the connected account (or all data before connecting).
                if not account.garmin_user_id or str(item.get("userId")) != account.garmin_user_id:
                    log.warning("ignoring %s item for unknown userId %s", summary_type, item.get("userId"))
                    continue
                if "callbackURL" in item:  # Ping mode: fetch the data ourselves.
                    resp = httpx.get(
                        item["callbackURL"],
                        headers={"Authorization": f"Bearer {oauth.access_token(db)}"},
                        timeout=60,
                    )
                    resp.raise_for_status()
                    fetched = resp.json()
                    fetched_items = fetched if isinstance(fetched, list) else _items(fetched, summary_type)
                else:
                    fetched_items = [item]
                if handler:
                    for fi in fetched_items:
                        handler(db, fi)
        raw.processed = True
        db.commit()
    except Exception as exc:  # Keep the raw row; mark the error for replay.
        db.rollback()
        log.exception("failed to process payload %s", raw_id)
        raw = db.get(RawPayload, raw_id)
        if raw:
            raw.error = repr(exc)[:2000]
            db.commit()
    finally:
        db.close()


@router.post("/garmin/push/{secret}/{summary_type}")
async def receive(secret: str, summary_type: str, request: Request, background: BackgroundTasks):
    expected = get_settings().webhook_secret
    if not expected or not hmac.compare_digest(secret, expected):
        raise HTTPException(status_code=404)
    known = set(HANDLERS) | IGNORED | {"deregistrations", "userPermissionsChange"}
    if summary_type not in known:
        raise HTTPException(status_code=404)
    body = await request.json()
    if summary_type in IGNORED:
        return {"ok": True}
    db = SessionLocal()
    try:
        raw = RawPayload(summary_type=summary_type, body=body)
        db.add(raw)
        db.commit()
        raw_id = raw.id
    finally:
        db.close()
    background.add_task(process_payload, raw_id)
    return {"ok": True}
