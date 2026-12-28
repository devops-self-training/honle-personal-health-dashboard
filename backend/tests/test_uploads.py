"""Large files sent in parts."""

import io
import os
import time
import zipfile
from pathlib import Path

import pytest

from app import auth
from app.config import get_settings
from app.db import system_session, user_session
from app.models import Activity, User
from tests.test_fit_import import make_fit

ID = "5a1f0a4e-6c1b-4a53-9a55-0f3f6f0a7b11"
URL = f"/api/import/{ID}"


@pytest.fixture()
def export() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("1_ACTIVITY.fit", make_fit())
    return buf.getvalue()


def put(c, offset: int, data: bytes):
    return c.put(URL, params={"offset": offset}, files={"part": data})


def files() -> list[Path]:
    return list(Path(get_settings().upload_dir).iterdir())


def test_parts_become_one_file(authed, db, export):
    half = len(export) // 2
    assert put(authed, 0, export[:half]).json() == {"size": half}
    assert put(authed, 0, export[:half]).json() == {"size": half}  # sent again after a lost answer
    assert authed.post(f"{URL}/finish", json={"name": "export.zip", "size": len(export)}).status_code == 409
    assert put(authed, half + 1, b"x").status_code == 409
    assert put(authed, half, export[half:]).json() == {"size": len(export)}
    job = authed.post(f"{URL}/finish", json={"name": "export.zip", "size": len(export)}).json()
    done = next(j for j in authed.get("/api/jobs").json() if j["id"] == job["id"])
    assert done["status"] == "done", done
    assert db.query(Activity).count() == 1 and files() == []
    assert authed.post(f"{URL}/finish", json={"name": "export.zip", "size": len(export)}).status_code == 404


def test_limits(authed, monkeypatch):
    assert authed.put("/api/import/not-an-id", params={"offset": 0}, files={"part": b"x"}).status_code == 422
    assert put(authed, -1, b"x").status_code == 422
    put(authed, 0, b"1234")
    assert authed.post(f"{URL}/finish", json={"name": "../../etc/passwd", "size": 4}).status_code == 400
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "5")
    get_settings.cache_clear()
    assert put(authed, 4, b"56").status_code == 413
    assert files() == []


def test_abandoned_uploads_are_deleted(authed):
    put(authed, 0, b"old")
    [old] = files()
    os.utime(old, (time.time() - 25 * 3600,) * 2)
    authed.put("/api/import/00000000-0000-0000-0000-000000000001", params={"offset": 0}, files={"part": b"new"})
    assert [f.read_bytes() for f in files()] == [b"new"]


def test_parts_of_another_user(authed, client):
    put(authed, 0, b"owner")
    with system_session() as system:
        member = User(email="member@example.test")
        system.add(member)
        system.commit()
    client.cookies.clear()
    client.cookies.set(auth.COOKIE, auth._serializer().dumps({"uid": member.id}))
    assert client.post(f"{URL}/finish", json={"name": "a.zip", "size": 5}).status_code == 404
    assert put(client, 5, b"x").status_code == 409
    put(client, 0, b"member")
    assert sorted(f.read_bytes() for f in files()) == [b"member", b"owner"]
    with user_session(member.id) as db:
        assert db.query(Activity).count() == 0
