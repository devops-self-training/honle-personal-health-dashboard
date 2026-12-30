import os

from argon2 import PasswordHasher
from cryptography.fernet import Fernet

os.environ.update(
    DATABASE_URL="sqlite://",
    WEBHOOK_SECRET="hook-secret",
    ADMIN_USERNAME="admin",
    ADMIN_PASSWORD_HASH=PasswordHasher().hash("pw"),
    FERNET_KEY=Fernet.generate_key().decode(),
    SECRET_KEY="test-" + "x" * 40,
    COOKIE_SECURE="false",
    PUBLIC_BASE_URL="https://example.test",
    OWNER_EMAIL="owner@example.test",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import db as db_module  # noqa: E402
from app import users  # noqa: E402
from app.config import get_settings  # noqa: E402

OWNER_ID = 1


@pytest.fixture()
def db(tmp_path, monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = db_module.init_engine(f"sqlite:///{tmp_path / 'test.db'}")
    db_module.Base.metadata.create_all(engine)
    with db_module.system_session() as system:
        users.ensure_owner(system)
    with db_module.user_session(OWNER_ID) as session:
        yield session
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
