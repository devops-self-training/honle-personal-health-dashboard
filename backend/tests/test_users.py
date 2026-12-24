"""User management, the owner, sign-in and key rotation."""

import pytest
from cryptography.fernet import Fernet

from app import auth, crypto, rotate_keys, users
from app.config import get_settings
from app.db import system_session, user_session
from app.garmin.oauth import get_account
from app.models import User


def test_owner_is_created_once(db):
    with system_session() as system:
        users.ensure_owner(system)
        [owner] = system.query(User).all()
        assert (owner.email, owner.role) == ("owner@example.test", "admin")


def test_me(authed):
    me = authed.get("/api/auth/me").json()
    assert me["email"] == "owner@example.test" and me["role"] == "admin" and "mcp_token_hash" not in me


def test_old_session_cookie_is_rejected(client):
    client.cookies.set(auth.COOKIE, auth._serializer().dumps({"user": "admin"}))
    assert client.get("/api/auth/me").status_code == 401


def test_lockout_is_per_username(client):
    auth._failures.clear()
    for _ in range(auth.MAX_FAILURES):
        assert client.post("/api/auth/login", json={"username": "guess", "password": "x"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "guess", "password": "x"}).status_code == 429
    assert client.post("/api/auth/login", json={"username": "admin", "password": "pw"}).status_code == 200


def test_invite_change_and_delete(authed):
    user = authed.post("/api/users", json={"email": " New@Example.test "}).json()
    assert user["email"] == "new@example.test" and user["role"] == "member" and user["active"]
    assert authed.post("/api/users", json={"email": "new@example.test"}).status_code == 409
    assert authed.post("/api/users", json={"email": "nonsense"}).status_code == 422
    assert authed.patch(f"/api/users/{user['id']}", json={"role": "admin"}).json()["role"] == "admin"
    assert len(authed.get("/api/users").json()) == 2
    assert authed.delete(f"/api/users/{user['id']}").status_code == 200
    assert authed.delete(f"/api/users/{user['id']}").status_code == 404


def test_the_last_admin_stays(authed):
    me = authed.get("/api/auth/me").json()
    assert authed.patch(f"/api/users/{me['id']}", json={"role": "member"}).status_code == 400
    assert authed.patch(f"/api/users/{me['id']}", json={"active": False}).status_code == 400
    assert authed.delete(f"/api/users/{me['id']}").status_code == 400
    assert authed.post("/api/account/delete", json={"email": me["email"]}).status_code == 400
    authed.post("/api/users", json={"email": "second@example.test", "role": "admin"})
    assert authed.post("/api/account/delete", json={"email": "wrong@example.test"}).status_code == 400
    assert authed.post("/api/account/delete", json={"email": me["email"]}).status_code == 200


def test_ai_reviews_need_consent(authed, monkeypatch):
    from app import workers_ai

    monkeypatch.setattr(workers_ai, "enabled", lambda: True)
    monkeypatch.setattr(workers_ai, "chat", lambda prompt: pytest.fail("data was sent"))
    authed.put("/api/account", json={"ai_reviews_enabled": False})
    status = authed.get("/api/claude/ai").json()
    assert status["available"] and not status["enabled"]
    assert authed.post("/api/claude/overview/ai-review").status_code == 403
    assert authed.post("/api/claude/activity/1/ai-review").status_code == 403


def test_key_rotation(db, monkeypatch):
    old = get_settings().fernet_key
    get_account(db).personal_token_enc = crypto.encrypt("secret")
    db.commit()

    new = Fernet.generate_key().decode()
    monkeypatch.setenv("FERNET_KEY", f"{new}, {old}")
    get_settings.cache_clear()
    assert rotate_keys.main() == 1

    monkeypatch.setenv("FERNET_KEY", new)
    get_settings.cache_clear()
    with user_session(db.user_id) as fresh:
        assert crypto.decrypt(get_account(fresh).personal_token_enc) == "secret"
    get_settings.cache_clear()
