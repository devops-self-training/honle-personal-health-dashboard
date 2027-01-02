"""Settings, file import, jobs and Garmin connection management."""

import os
import shutil
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock, user_settings, users
from app.api.common import row
from app.auth import get_db, get_system_db, require_user
from app.config import get_settings
from app.db import open_session, system_session
from app.garmin import oauth, personal
from app.garmin.backfill import BACKFILL_TYPES, run_backfill
from app.garmin.mapping import HANDLERS
from app.garmin.webhooks import ACCOUNT_EVENTS, process_payload
from app.i18n import current_lang, tr, use_lang
from app.ingest.fit import import_file
from app.models import Job, RawPayload, User

router = APIRouter(dependencies=[Depends(require_user)])

ALLOWED_UPLOADS = (".fit", ".zip")
PARTIAL = ".part"
ABANDONED_AFTER_S = 24 * 3600


@router.get("/api/settings")
def get_user_settings(db: Session = Depends(get_db)):
    return user_settings.get_all(db)


@router.put("/api/settings")
def put_user_settings(values: dict[str, float], db: Session = Depends(get_db)):
    try:
        return user_settings.update(db, values)
    except KeyError as exc:
        raise HTTPException(400, f"unknown setting {exc}") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


def _run_import(job_id: int, user_id: int, path: str, lang: str = "en") -> None:
    with use_lang(lang):
        _import(job_id, user_id, path)


def _import(job_id: int, user_id: int, path: str) -> None:
    db = open_session(user_id)
    job = db.get(Job, job_id)
    try:
        job.status = "running"
        db.commit()
        stats = import_file(db, path)
        job.status = "done"
        job.detail = tr("job.import_done", activities=stats["activities"], days=stats["days"], sleeps=stats["sleeps"])
    except Exception as exc:
        db.rollback()
        job = db.get(Job, job_id)
        job.status, job.detail = "error", repr(exc)[:2000]
    finally:
        db.commit()
        db.close()
        Path(path).unlink(missing_ok=True)


def _checked_name(name: str | None) -> str:
    name = os.path.basename(name or "")
    if not name.lower().endswith(ALLOWED_UPLOADS):
        raise HTTPException(400, tr("admin.upload_type"))
    return name


def _upload_dir() -> Path:
    path = Path(get_settings().upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _start_import(db: Session, background: BackgroundTasks, path: Path, name: str) -> dict:
    job = Job(kind="import", detail=name)
    db.add(job)
    db.commit()
    background.add_task(_run_import, job.id, job.user_id, str(path), current_lang.get())
    return row(job)


@router.post("/api/import", responses={400: {"description": "Not a .fit or .zip file"}, 413: {"description": "File too large"}})
def upload(file: UploadFile, background: BackgroundTasks, db: Session = Depends(get_db)):
    name = _checked_name(file.filename)
    # The suffix comes from the allowlist, not the client, so the path holds no user input.
    suffix = next(ext for ext in ALLOWED_UPLOADS if name.lower().endswith(ext))
    dest = _upload_dir() / f"{uuid.uuid4().hex}{suffix}"
    limit = get_settings().max_upload_bytes
    with dest.open("wb") as out:
        while chunk := file.file.read(1024**2):
            out.write(chunk)
            if out.tell() > limit:
                break
        too_large = out.tell() > limit
    if too_large:
        dest.unlink()
        raise HTTPException(413, tr("admin.too_large"))
    return _start_import(db, background, dest, name)


# Large files arrive in parts, because proxies such as Cloudflare limit the size of one request.


def _partial_file(user: User, upload_id: uuid.UUID) -> Path:
    """The user id is in the name, so nobody can add to or import the upload of another user."""
    return _upload_dir() / f"user{user.id}-{upload_id.hex}{PARTIAL}"


def _delete_abandoned_uploads() -> None:
    for path in _upload_dir().glob(f"*{PARTIAL}"):
        if time.time() - path.stat().st_mtime > ABANDONED_AFTER_S:
            path.unlink(missing_ok=True)


@router.put("/api/import/{upload_id}", responses={409: {"description": "An earlier part is missing"}, 413: {"description": "File too large"}})
def upload_part(upload_id: uuid.UUID, part: UploadFile, offset: int = Query(ge=0), user: User = Depends(require_user)):
    """Write one part at `offset`. Sending a part again is safe: it overwrites the same bytes."""
    path = _partial_file(user, upload_id)
    if offset == 0:
        _delete_abandoned_uploads()
        path.touch()
    size = path.stat().st_size if path.exists() else 0
    if offset > size:
        raise HTTPException(409, tr("admin.part_missing"))
    if offset + (part.size or 0) > get_settings().max_upload_bytes:
        path.unlink()
        raise HTTPException(413, tr("admin.too_large"))
    with path.open("r+b") as out:
        out.seek(offset)
        shutil.copyfileobj(part.file, out)
        out.truncate()
        return {"size": out.tell()}


class FinishUploadIn(BaseModel):
    name: str = Field(max_length=255)
    size: int


@router.post("/api/import/{upload_id}/finish", responses={400: {"description": "Not a .fit or .zip file"}, 404: {"description": "Upload not found"}, 409: {"description": "Upload incomplete"}})
def finish_upload(upload_id: uuid.UUID, body: FinishUploadIn, background: BackgroundTasks, user: User = Depends(require_user), db: Session = Depends(get_db)):
    name = _checked_name(body.name)
    path = _partial_file(user, upload_id)
    if not path.exists():
        raise HTTPException(404, tr("admin.upload_missing"))
    if path.stat().st_size != body.size:
        raise HTTPException(409, tr("admin.upload_incomplete"))
    dest = path.with_name(f"{uuid.uuid4().hex}{Path(name).suffix.lower()}")
    path.rename(dest)
    return _start_import(db, background, dest, name)


@router.get("/api/jobs")
def jobs(db: Session = Depends(get_db)):
    return [row(j) for j in db.query(Job).order_by(Job.id.desc()).limit(20)]


def _portal_status() -> dict:
    """Setup values for the Garmin portal and payload counts of all users. The URLs contain a secret."""
    s = get_settings()
    base = s.public_base_url.rstrip("/")
    webhook_types = [*HANDLERS, *ACCOUNT_EVENTS]
    with system_session() as db:
        counts = dict(db.query(RawPayload.summary_type, func.count()).group_by(RawPayload.summary_type).all())
        errors = db.query(func.count()).select_from(RawPayload).filter(RawPayload.error.isnot(None)).scalar()
    return {
        "redirect_uri": oauth.redirect_uri(),
        "webhooks": {t: f"{base}/garmin/push/{s.webhook_secret}/{t}" for t in webhook_types} if s.webhook_secret else {},
        "payload_counts": counts,
        "payload_errors": errors,
        "backfill_types": BACKFILL_TYPES,
    }


@router.get("/api/garmin/status")
def garmin_status(user: User = Depends(require_user), db: Session = Depends(get_db)):
    s = get_settings()
    account = oauth.get_account(db)
    db.commit()
    return {
        "configured": bool(s.garmin_client_id and s.garmin_client_secret),
        "connected": account.connected,
        "garmin_user_id": account.garmin_user_id,
        "permissions": account.permissions,
        "portal": _portal_status() if user.role == users.ADMIN else None,
    }


@router.post("/api/garmin/connect")
def garmin_connect(db: Session = Depends(get_db)):
    try:
        return {"url": oauth.start_connect(db)}
    except RuntimeError as exc:
        raise HTTPException(400, str(exc)) from None


@router.get("/garmin/callback")
def garmin_callback(code: str | None = None, state: str | None = None, error: str | None = None, db: Session = Depends(get_db)):
    if error or not code or not state:
        return RedirectResponse(f"/settings?garmin=error&reason={error or 'missing_code'}")
    try:
        oauth.finish_connect(db, code, state)
    except PermissionError:
        return RedirectResponse("/settings?garmin=error&reason=state")
    except IntegrityError:
        return RedirectResponse("/settings?garmin=error&reason=already_used_by_another_user")
    except Exception:
        return RedirectResponse("/settings?garmin=error&reason=token")
    return RedirectResponse("/settings?garmin=connected")


@router.post("/api/garmin/backfill", responses={400: {"description": "Garmin is not connected"}})
def garmin_backfill(background: BackgroundTasks, db: Session = Depends(get_db)):
    if not oauth.get_account(db).connected:
        raise HTTPException(400, tr("admin.connect_first"))
    days = int(user_settings.get_all(db)["backfill_days"])
    job = Job(kind="backfill", detail=tr("job.backfill_days", days=days))
    db.add(job)
    db.commit()
    background.add_task(run_backfill, job.id, job.user_id, days, current_lang.get())
    return row(job)


@router.post("/api/garmin/disconnect")
def garmin_disconnect(db: Session = Depends(get_db)):
    oauth.disconnect(db)
    return {"ok": True}


@router.post("/api/garmin/replay")
def garmin_replay(background: BackgroundTasks, db: Session = Depends(get_system_db)):
    """Re-run normalising for payloads that failed or never finished, for all users."""
    ids = [i for (i,) in db.query(RawPayload.id).filter((RawPayload.processed.is_(False)) | (RawPayload.error.isnot(None)))]
    for raw_id in ids:
        db.get(RawPayload, raw_id).error = None
    db.commit()
    for raw_id in ids:
        background.add_task(process_payload, raw_id)
    return {"queued": len(ids)}


# --- Garmin Connect Personal API (per-user API key) ---


class KeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=2000)


class SyncIn(BaseModel):
    days: int | None = Field(default=None, ge=1, le=personal.MAX_SYNC_DAYS)


@router.get("/api/personal/status")
def personal_status(db: Session = Depends(get_db)):
    account = oauth.get_account(db)
    db.commit()
    return {"has_key": account.personal_token_enc is not None, "last_sync": account.personal_last_sync}


@router.put("/api/personal/key", responses={400: {"description": "Invalid key"}, 502: {"description": "Garmin could not be reached"}})
def personal_save_key(body: KeyIn, db: Session = Depends(get_db)):
    api = personal.PersonalApi(body.api_key)
    try:
        bearer = api.authenticate()
    except personal.PersonalApiError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception as exc:
        raise HTTPException(502, tr("admin.garmin_unreachable", error=type(exc).__name__)) from None
    finally:
        api.close()
    personal.save_key(db, body.api_key)
    expires = personal.token_expiry(bearer)
    return {"ok": True, "token_expires": expires}


@router.delete("/api/personal/key")
def personal_delete_key(db: Session = Depends(get_db)):
    oauth.get_account(db).personal_token_enc = None
    db.commit()
    return {"ok": True}


@router.post("/api/personal/sync", responses={400: {"description": "No key saved"}, 409: {"description": "A sync is already running"}})
def personal_sync(body: SyncIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    if not personal.stored_key(db):
        raise HTTPException(400, tr("admin.save_key_first"))
    if db.query(Job).filter(Job.kind == "sync", Job.status.in_(["queued", "running"])).count():
        raise HTTPException(409, tr("admin.sync_running"))
    job = Job(kind="sync", detail=tr("job.sync_last_days", days=body.days) if body.days else tr("job.sync_since_last"))
    db.add(job)
    db.commit()
    background.add_task(personal.run_sync_job, job.id, job.user_id, body.days, current_lang.get(), clock.current_offset.get())
    return row(job)
