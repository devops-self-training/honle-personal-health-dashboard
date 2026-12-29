"""Protections from the security review: cross-site writes, headers, logs, lockout, limits and sessions."""

import io
import json
import logging
import zipfile

import pytest

from app import auth, security
from app.config import get_settings
from app.garmin import webhooks
from app.ingest import fit


@pytest.fixture(autouse=True)
def clean_failures():
    auth._failures.clear()
    yield
    auth._failures.clear()


# --- cross-site writes ---


@pytest.mark.parametrize(
    "headers, refused",
    [
        ({"Sec-Fetch-Site": "same-origin"}, False),
        ({"Sec-Fetch-Site": "none"}, False),
        ({"Sec-Fetch-Site": "cross-site"}, True),
        # Another subdomain of the same domain is the same site, which SameSite=Lax lets through.
        ({"Sec-Fetch-Site": "same-site"}, True),
        ({"Origin": "https://evil.example"}, True),
        ({"Origin": "null"}, True),
        ({"Origin": "http://testserver"}, False),
        ({}, False),
    ],
)
def test_cross_site_writes_are_refused(authed, headers, refused):
    r = authed.post("/api/claude/connector", headers=headers)
    assert (r.status_code == 403) == refused, r.text


def test_reads_and_server_routes_are_not_checked(authed):
    assert authed.get("/api/auth/me", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200
    # Garmin and claude.ai call these; the secret in the path is the check.
    r = authed.post("/garmin/push/wrong/dailies", headers={"Sec-Fetch-Site": "cross-site"}, json={})
    assert r.status_code == 404


# --- response headers ---


def test_security_headers(authed):
    r = authed.get("/api/auth/me")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert authed.get("/api/docs").headers["content-security-policy"] == "frame-ancestors 'none'"


# --- secrets in the access log ---


def test_access_log_hides_secrets():
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "POST", "/garmin/push/s3cret/dailies?x=1", "1.1", 200), None)
    security.RedactSecrets().filter(record)
    assert "s3cret" not in record.getMessage() and "/garmin/push/***/dailies" in record.getMessage()
    record.args = ("1.2.3.4:5", "GET", "/mcp/tok3n/", "1.1", 200)
    security.RedactSecrets().filter(record)
    assert record.getMessage().endswith('"GET /mcp/***/ HTTP/1.1" 200')


# --- secret key ---


@pytest.mark.parametrize("key, ok", [("", False), ("change-me", False), ("x" * 31, False), ("x" * 32, True)])
def test_weak_secret_key_stops_startup(monkeypatch, key, ok):
    monkeypatch.setenv("SECRET_KEY", key)
    get_settings.cache_clear()
    try:
        if ok:
            security.check_secret_key()
        else:
            with pytest.raises(RuntimeError):
                security.check_secret_key()
    finally:
        get_settings.cache_clear()


# --- login lockout ---


def _login(client, password="bad", ip="203.0.113.1"):
    return client.post("/api/auth/login", json={"username": "admin", "password": password}, headers={"X-Forwarded-For": ip}).status_code


def test_lockout_per_username_survives_changing_address(client, monkeypatch):
    # The test client has no proxy in front; count each fake address as a client of its own.
    monkeypatch.setattr(auth, "MAX_FAILURES_PER_USERNAME", 8)
    from starlette.requests import Request

    monkeypatch.setattr(Request, "client", property(lambda self: type("C", (), {"host": self.headers.get("x-forwarded-for", "?")})()))
    assert [_login(client, ip=f"203.0.113.{i}") for i in range(8)] == [401] * 8
    # A new address no longer helps, and neither does the right password.
    assert _login(client, ip="198.51.100.1") == 429
    assert _login(client, password="pw", ip="198.51.100.2") == 429


def test_failure_tracking_is_bounded(monkeypatch):
    monkeypatch.setattr(auth, "MAX_TRACKED", 10)
    for i in range(30):
        auth._failures[(f"10.0.0.{i}", "admin")] = [0.0]
    auth._failures[("*", "admin")] = [1e12]
    auth._forget_old_failures(1e12)
    assert list(auth._failures) == [("*", "admin")]


# --- sessions ---


def test_sign_out_everywhere_ends_other_sessions(client, authed):
    stolen = authed.cookies.get(auth.COOKIE)
    assert authed.post("/api/account/sign-out-everywhere").status_code == 200
    client.cookies.set(auth.COOKIE, stolen)
    assert client.get("/api/auth/me").status_code == 401
    assert _login(client, password="pw") == 200
    assert client.get("/api/auth/me").status_code == 200


# --- uploads and archives ---


def test_single_upload_has_a_size_limit(authed, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "10")
    get_settings.cache_clear()
    r = authed.post("/api/import", files={"file": ("a.fit", b"x" * 11)})
    get_settings.cache_clear()
    assert r.status_code == 413


def _zip(entries: dict) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    buf.seek(0)
    return buf


def test_oversized_entries_are_skipped(db, monkeypatch):
    monkeypatch.setattr(fit, "MAX_FIT_BYTES", 100)
    monkeypatch.setattr(fit, "MAX_JSON_BYTES", 100)
    seen = []
    monkeypatch.setattr(fit, "import_fit", lambda _db, fh: seen.append(len(fh.read())) or False)
    big_json = json.dumps([{"calendarDate": "2026-01-01", "pad": "x" * 200}])
    stats = fit.import_zip(db, _zip({"a.fit": b"\0" * 50, "b.fit": b"\0" * 5000, "x_udsFile.json": big_json}))
    assert seen == [50] and stats["days"] == 0


def test_entry_never_reads_past_the_limit():
    archive = zipfile.ZipFile(_zip({"a.fit": b"\0" * 5000}))
    with pytest.raises(fit.EntryTooLarge):
        fit._read_entry(archive, archive.infolist()[0], 100)
    # zipfile stops at the size the archive declares, so a smaller claim cannot yield more: it fails instead.
    info = archive.infolist()[0]
    info.file_size = 10
    with pytest.raises(zipfile.BadZipFile):
        fit._read_entry(archive, info, 100)


def test_nesting_is_limited(db, monkeypatch):
    seen = []
    monkeypatch.setattr(fit, "import_fit", lambda _db, fh: seen.append(1) or False)
    inner = _zip({"a.fit": b"\0"}).getvalue()
    for _ in range(fit.MAX_NESTING + 1):
        inner = _zip({"n.zip": inner}).getvalue()
    fit.import_zip(db, io.BytesIO(inner))
    assert seen == []
    fit.import_zip(db, io.BytesIO(_zip({"n.zip": _zip({"a.fit": b"\0"}).getvalue()}).getvalue()))
    assert seen == [1]


# --- Garmin ping callbacks ---


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/steal",
        "http://apis.garmin.com/x",
        "https://apis.garmin.com.evil.example/x",
        "https://user@apis.garmin.com/x",
        "https://apis.garmin.com:8443/x",
        "https://10.0.0.1/x",
    ],
)
def test_callback_url_must_be_garmin(db, monkeypatch, url):
    called = []
    monkeypatch.setattr(webhooks.httpx, "get", lambda *a, **k: called.append(a))
    with pytest.raises(ValueError):
        webhooks._fetch_items(db, {"callbackURL": url}, "dailies")
    assert called == []
