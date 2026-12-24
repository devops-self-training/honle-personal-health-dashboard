"""Migration 0008 on Postgres with existing data. Runs in CI, where TEST_POSTGRES_URL is set."""

import os

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext

from app import db as db_module
from app import models  # noqa: F401
from app.config import get_settings

SERVER = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not SERVER, reason="TEST_POSTGRES_URL is not set")

DATA = """
INSERT INTO daily_summary (day, steps) VALUES ('2026-01-01', 10), ('2026-01-02', 20);
INSERT INTO hr_hourly (hour_local, hr_sum, hr_count) VALUES ('2026-01-01 10:00', 60, 1);
INSERT INTO sleep (day, tz_offset_s) VALUES ('2026-01-01', 0);
INSERT INTO hrv (day) VALUES ('2026-01-01');
INSERT INTO body_comp (measured_at) VALUES ('2026-01-01');
INSERT INTO user_metrics (day) VALUES ('2026-01-01');
INSERT INTO setting (key, value) VALUES ('max_hr', '180');
INSERT INTO ai_memory (kind, notes, memory) VALUES ('health', '', '');
INSERT INTO journal_entry (day, tags) VALUES ('2026-01-01', '[]');
INSERT INTO activity (id, start_time, tz_offset_s, activity_type, source) VALUES (7, '2026-01-01', 0, 'running', 'api');
INSERT INTO activity_sample (activity_id, ts) VALUES (7, '2026-01-01');
INSERT INTO health_review (kind, days, source, text) VALUES ('health', 7, 'x', 'x');
INSERT INTO job (kind, status) VALUES ('sync', 'done');
INSERT INTO goal (kind, distance_m, start_day, deadline) VALUES ('run_distance', 5000, '2026-01-01', '2026-02-01');
INSERT INTO garmin_account (personal_token_enc, connected) VALUES ('token', false), (NULL, false);
INSERT INTO raw_payload (summary_type, body, processed) VALUES ('dailies', '{}', true);
"""


@pytest.fixture()
def engine(monkeypatch):
    """An empty database of its own, removed afterwards."""
    server = sa.create_engine(SERVER, isolation_level="AUTOCOMMIT")
    name = "migration_test"
    with server.connect() as conn:
        conn.execute(sa.text(f"DROP DATABASE IF EXISTS {name}"))
        conn.execute(sa.text(f"CREATE DATABASE {name}"))
    engine = db_module.init_engine(sa.make_url(SERVER).set(database=name).render_as_string(hide_password=False))
    get_settings.cache_clear()
    yield engine
    engine.dispose()
    with server.connect() as conn:
        conn.execute(sa.text(f"DROP DATABASE {name}"))
    server.dispose()
    get_settings.cache_clear()


CONFIG = Config("alembic.ini")


def run_sql(engine, sql: str) -> None:
    with engine.begin() as conn:
        conn.exec_driver_sql(sql)


def test_existing_data_goes_to_the_owner(engine):
    command.upgrade(CONFIG, "0007")
    run_sql(engine, DATA)
    command.upgrade(CONFIG, "head")

    with db_module.system_session() as db:
        [owner] = db.query(models.User).all()
        assert (owner.email, owner.role, owner.active) == ("owner@example.test", "admin", True)
        assert db.query(models.GarminAccount).one().personal_token_enc == "token"  # The empty second row is gone.
        assert db.query(models.RawPayload).one().user_id == owner.id
    with db_module.user_session(owner.id) as db:
        assert db.query(models.DailySummary).count() == 2
        for table in db_module.Base.registry.mappers:
            if issubclass(table.class_, db_module.UserOwned):
                assert db.query(table.class_).count() >= 1, table
        assert db.query(models.ActivitySample).count() == 1

    # A second user can have the same day and the same start time.
    run_sql(engine, "INSERT INTO app_user (email, role, active, ai_reviews_enabled) VALUES ('b@example.test', 'member', true, false)")
    run_sql(engine, "INSERT INTO daily_summary (user_id, day) SELECT max(id), '2026-01-01' FROM app_user")
    run_sql(engine, "INSERT INTO activity (user_id, start_time, tz_offset_s, activity_type, source) SELECT max(id), '2026-01-01', 0, 'x', 'x' FROM app_user")
    with pytest.raises(RuntimeError, match="more than one user"):
        command.downgrade(CONFIG, "0007")

    run_sql(engine, "DELETE FROM app_user WHERE email = 'b@example.test'")
    command.downgrade(CONFIG, "0007")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM daily_summary").scalar() == 2
    command.upgrade(CONFIG, "head")


def test_data_without_an_owner_email_stops_the_migration(engine, monkeypatch):
    command.upgrade(CONFIG, "0007")
    run_sql(engine, "INSERT INTO hrv (day) VALUES ('2026-01-01')")
    monkeypatch.setenv("OWNER_EMAIL", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="OWNER_EMAIL"):
        command.upgrade(CONFIG, "head")
    with engine.connect() as conn:  # Nothing changed.
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0007"


def test_migrations_match_the_models(engine):
    command.upgrade(CONFIG, "head")
    with engine.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), db_module.Base.metadata) == []
