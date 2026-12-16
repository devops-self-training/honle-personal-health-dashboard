import os

from argon2 import PasswordHasher
from cryptography.fernet import Fernet

os.environ.update(
    WEBHOOK_SECRET="hook-secret",
    ADMIN_USERNAME="admin",
    ADMIN_PASSWORD_HASH=PasswordHasher().hash("pw"),
    FERNET_KEY=Fernet.generate_key().decode(),
    SECRET_KEY="test",
    COOKIE_SECURE="false",
    PUBLIC_BASE_URL="https://example.test",
    MCP_SECRET="mcp-secret",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db as db_module  # noqa: E402
from app import models  # noqa: E402,F401
from app.config import get_settings  # noqa: E402


@pytest.fixture()
def db(tmp_path, monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = db_module.init_engine(f"sqlite:///{tmp_path / 'test.db'}")
    db_module.Base.metadata.create_all(engine)
    session = db_module.SessionLocal()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture()
def client(db):
    from app.main import app

    return TestClient(app)


@pytest.fixture()
def authed(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "pw"})
    assert r.status_code == 200
    return client


@pytest.fixture()
def connected(db):
    from app.garmin.oauth import get_account

    account = get_account(db)
    account.garmin_user_id = "user-1"
    account.connected = True
    db.commit()
    return account
