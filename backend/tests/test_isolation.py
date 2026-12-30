"""One user must never see or change another user's data.

Every API route and MCP tool is called as a viewer, before and after the victim gets
data. The answers must be the same, and the victim's rows must not change. A new route
or tool without a line in the tables below fails the test.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, text, update

from app import auth, users, workers_ai
from app.db import ActivityChild, Base, ScopedSession, SystemOnly, UserKeyed, UserOwned, system_session, user_session
from app.garmin import personal
from app.garmin.oauth import get_account
from app.models import (
    Activity,
    ActivityReview,
    ActivitySample,
    AiMemory,
    BestEffort,
    BodyComp,
    DailySummary,
    GarminAccount,
    Goal,
    HealthReview,
    HrHourly,
    Hrv,
    Job,
    JournalEntry,
    RawPayload,
    Setting,
    Sleep,
    User,
    UserIdentity,
    UserMetrics,
)

DAY = date.today() - timedelta(days=1)
UPLOAD_ID = "5a1f0a4e-6c1b-4a53-9a55-0f3f6f0a7b11"
START = datetime.combine(DAY, datetime.min.time()) + timedelta(hours=6)
MODELS = [m.class_ for m in Base.registry.mappers]
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def fill(user_id: int, n: int) -> None:
    """One row in every table, on the same day and at the same time for every user. `n` makes the values differ."""
    with user_session(user_id) as db:
        activity = Activity(start_time=START, activity_type=f"running{n}", name=f"run {n}", distance_m=1000 + n, duration_s=300 + n, avg_hr=140, garmin_activity_id=n)
        activity.samples = [ActivitySample(ts=START + timedelta(seconds=i), lat=10 + i * 1e-4, lon=100 + n, hr=140, speed_mps=3) for i in range(60)]
        activity.reviews = [ActivityReview(text=f"review {n}")]
        db.add(activity)
        db.flush()
        db.add_all(
            [
                BestEffort(activity_id=activity.id, distance_m=1000, seconds=300 + n),
                HealthReview(kind="health", days=7, text=f"health {n}"),
                HealthReview(kind="sleep", days=7, text=f"sleep {n}"),
                AiMemory(kind="health", notes=f"notes {n}", memory=f"memory {n}"),
                AiMemory(kind="sleep", notes=f"notes {n}", memory=f"memory {n}"),
                DailySummary(day=DAY, steps=1000 + n, resting_hr=50 + n, stress_avg=20 + n, intensity_minutes=n, body_battery_high=50 + n),
                HrHourly(hour_local=START, hr_sum=100 + n, hr_count=1),
                Sleep(day=DAY, duration_s=20000 + n, score=60 + n, start_time=START - timedelta(hours=7), end_time=START),
                Hrv(day=DAY, last_night_avg=40 + n, status=f"status {n}"),
                BodyComp(measured_at=START, weight_kg=60 + n),
                UserMetrics(day=DAY, vo2max=40 + n),
                JournalEntry(day=DAY, tags=["alcohol"], note=f"note {n}"),
                Goal(kind="run_distance", distance_m=5000 + n, start_day=DAY, deadline=DAY + timedelta(days=30)),
                Setting(key="max_hr", value=str(180 + n)),
                Job(kind="sync", status="running", detail=f"job {n}"),
            ]
        )
        account = get_account(db)
        account.garmin_user_id, account.connected = f"garmin-{n}", True
        account.personal_last_sync = DAY
        db.commit()


def rows(user_id: int) -> dict:
    """Everything a user owns, read without the filter under test."""
    out = {}
    with system_session() as db:
        for model in MODELS:
            if issubclass(model, SystemOnly):
                continue
            q = db.query(model)
            if issubclass(model, ActivityChild):
                q = q.join(Activity, Activity.id == model.activity_id).filter(Activity.user_id == user_id)
            else:
                q = q.filter(model.user_id == user_id)
            out[model.__name__] = sorted(str({c.key: getattr(o, c.key) for c in model.__mapper__.column_attrs}) for o in q)
    return out


def ids(user_id: int) -> dict:
    with system_session() as db:

        def first(model):
            return db.query(model.id).filter(model.user_id == user_id).order_by(model.id).first()[0]

        activity = first(Activity)
        review = db.query(ActivityReview.id).filter(ActivityReview.activity_id == activity).scalar()
        return {"activity_id": activity, "goal_id": first(Goal), "health_review_id": first(HealthReview), "review_id": review, "user_id": user_id, "upload_id": UPLOAD_ID, "day": DAY}


@pytest.fixture()
def pair(db):
    """The owner (an admin) and a member."""
    with system_session() as system:
        member = User(email="member@example.test")
        system.add(member)
        system.commit()
        return db.user_id, member.id


@contextmanager
def signed_in(user_id: int):
    from app.main import app

    c = TestClient(app, follow_redirects=False)
    c.cookies.set(auth.COOKIE, auth._serializer().dumps({"uid": user_id}))
    yield c


# --- every route ---

# Read routes: path -> query. Called with the victim's ids too.
READS = {
    "/api/settings": "",
    "/api/jobs": "",
    "/api/garmin/status": "",
    "/api/personal/status": "",
    "/api/dashboard": "",
    "/api/activities": "",
    "/api/activities/{activity_id}": "",
    "/api/health/daily": "",
    "/api/sleep": "",
    "/api/sleep/insights": "",
    "/api/sleep/night/{day}": "",
    "/api/body": "",
    "/api/training/load": "",
    "/api/training/records": "",
    "/api/goals": "",
    "/api/journal": "",
    "/api/journal/effects": "",
    "/api/claude/activity/{activity_id}": "",
    "/api/claude/overview": "",
    "/api/claude/connector": "",
    "/api/claude/ai": "",
    "/api/claude/memory": "?kind=sleep",
    "/api/claude/overview/reviews": "",
    "/api/claude/activity/{activity_id}/reviews": "",
    "/api/auth/me": "",
    "/api/account": "",
}

# Write routes a member may call: (method, path) -> (request arguments, expected status with the victim's ids).
WRITES = {
    ("PUT", "/api/settings"): ({"json": {"max_hr": 150}}, 200),
    ("POST", "/api/import"): ({"files": {"file": ("a.fit", b"not a fit file")}}, 200),
    # An id the victim uses does not lead to the victim's file, see test_parts_of_another_user.
    ("PUT", "/api/import/{upload_id}"): ({"params": {"offset": 5}, "files": {"part": b"x"}}, 409),
    ("POST", "/api/import/{upload_id}/finish"): ({"json": {"name": "a.zip", "size": 1}}, 404),
    ("POST", "/api/garmin/connect"): ({}, 400),
    ("GET", "/garmin/callback"): ({"params": {"code": "c", "state": "s"}}, 307),
    ("POST", "/api/garmin/backfill"): ({}, 200),
    ("POST", "/api/garmin/disconnect"): ({}, 200),
    ("PUT", "/api/personal/key"): ({"json": {"api_key": "a-valid-looking-key"}}, 200),
    ("POST", "/api/personal/sync"): ({"json": {"days": 1}}, 200),
    ("DELETE", "/api/personal/key"): ({}, 200),
    ("POST", "/api/goals"): ({"json": {"kind": "run_distance", "distance_m": 5000, "deadline": str(date.today())}}, 200),
    ("DELETE", "/api/goals/{goal_id}"): ({}, 404),
    ("PUT", "/api/journal/{day}"): ({"json": {"tags": [], "note": "mine"}}, 200),
    ("DELETE", "/api/journal/{day}"): ({}, 200),
    ("POST", "/api/claude/activity/{activity_id}/ai-review"): ({}, 404),
    ("POST", "/api/claude/overview/ai-review"): ({}, 200),
    ("PUT", "/api/claude/memory"): ({"json": {"notes": "mine", "memory": "mine"}}, 200),
    ("DELETE", "/api/claude/memory"): ({}, 200),
    ("DELETE", "/api/claude/overview/reviews/{health_review_id}"): ({}, 404),
    ("POST", "/api/claude/activity/{activity_id}/reviews"): ({"json": {"text": "mine"}}, 404),
    ("DELETE", "/api/claude/reviews/{review_id}"): ({}, 404),
    ("POST", "/api/claude/connector"): ({}, 200),
    ("DELETE", "/api/claude/connector"): ({}, 200),
    ("PUT", "/api/account"): ({"json": {"ai_reviews_enabled": True}}, 200),
    # Only the victim has a picture.
    ("GET", "/api/account/avatar"): ({}, 404),
    # Admin routes.
    ("GET", "/api/users"): ({}, 403),
    ("POST", "/api/users"): ({"json": {"email": "new@example.test"}}, 403),
    ("PATCH", "/api/users/{user_id}"): ({"json": {"active": False}}, 403),
    ("DELETE", "/api/users/{user_id}"): ({}, 403),
    ("POST", "/api/garmin/replay"): ({}, 403),
    # Last: it deletes the member.
    ("POST", "/api/account/delete"): ({"json": {"email": "owner@example.test"}}, 400),
    # After everything else: it ends the session.
    ("POST", "/api/account/sign-out-everywhere"): ({}, 200),
}

# Routes that work without a signed-in user.
PUBLIC = {
    ("GET", "/api/health"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"),
    ("GET", "/api/auth/methods"),
    ("GET", "/api/auth/login/sso"),
    ("GET", "/api/auth/callback"),
    ("POST", "/garmin/push/{secret}/{summary_type}"),
}


def routes() -> set[tuple[str, str]]:
    from app.main import app

    # Both review routes call their id `review_id`, but it is an id in different tables.
    # Routers are included lazily: iter_route_contexts gives each route with its full path.
    return {
        (method, r.path.replace("/overview/reviews/{review_id}", "/overview/reviews/{health_review_id}"))
        for r in iter_route_contexts(app.routes)
        if isinstance(r.route, APIRoute)
        for method in r.methods
    }


def test_every_route_is_covered(db):
    assert routes() == {("GET", p) for p in READS} | set(WRITES) | PUBLIC


def test_every_route_needs_a_login(client):
    unknown = dict.fromkeys(("activity_id", "goal_id", "health_review_id", "review_id", "user_id"), 1) | {"day": DAY, "upload_id": UPLOAD_ID}
    for method, path in routes() - PUBLIC:
        assert client.request(method, path.format(**unknown)).status_code == 401, (method, path)


def read_all(c: TestClient, victim_ids: dict) -> dict:
    return {path: (r.status_code, r.json()) for path, query in READS.items() for r in [c.get(path.format(**victim_ids) + query)]}


@pytest.mark.parametrize("viewer_is_admin", [False, True])
def test_reads_do_not_depend_on_other_users(pair, viewer_is_admin):
    viewer, victim = pair if viewer_is_admin else pair[::-1]
    fill(viewer, 1)
    # The victim's first activity gets the next id.
    victim_ids = {**ids(viewer), "activity_id": ids(viewer)["activity_id"] + 1}
    with signed_in(viewer) as c:
        before = read_all(c, victim_ids)
        fill(victim, 2)
        assert ids(victim)["activity_id"] == victim_ids["activity_id"]
        after = read_all(c, victim_ids)
    assert after == before
    assert {path for path, (status, _) in after.items() if status != 200} == {"/api/activities/{activity_id}", "/api/claude/activity/{activity_id}"}
    # The check above means nothing if the routes return nothing.
    assert after["/api/dashboard"][1]["tiles"]["steps"]["value"] == 1001
    assert after["/api/activities"][1]["total"] == 1 and after["/api/activities"][1]["types"] == ["running1"]
    assert after["/api/claude/activity/{activity_id}/reviews"][1] == []


def test_writes_do_not_touch_other_users(pair, monkeypatch):
    victim, viewer = pair
    fill(viewer, 1)
    fill(victim, 2)
    with system_session() as db:
        db.get(User, viewer).ai_reviews_enabled = True
        victim_user = db.get(User, victim)
        victim_user.avatar, victim_user.avatar_type, victim_user.avatar_hash = b"\x89PNG", "image/png", "0" * 16
        db.query(Job).update({"status": "done"})
        db.commit()

    class NoGarmin:
        def __init__(self, *_args, **_kwargs):
            pass

        def authenticate(self):
            return "token"

        def close(self):
            pass

    monkeypatch.setattr(personal, "PersonalApi", NoGarmin)
    monkeypatch.setattr(workers_ai, "chat", lambda prompt: "answer\n<memory>mine</memory>")
    before, victim_ids = rows(victim), ids(victim)
    with signed_in(viewer) as c:
        for (method, path), (kwargs, expected) in WRITES.items():
            r = c.request(method, path.format(**victim_ids), **kwargs)
            assert r.status_code == expected, (method, path, r.text)
            assert rows(victim) == before, (method, path)


def test_deleting_a_user_removes_only_their_data(pair):
    owner, member = pair
    fill(owner, 1)
    fill(member, 2)
    with system_session() as db:
        db.add_all([RawPayload(summary_type="dailies", body={}, user_id=u) for u in pair])
        db.add(UserIdentity(issuer="i", subject="s", user_id=member))
        db.commit()
    before = rows(owner)
    assert all(before.values()) and all(rows(member).values())  # Every table has a row to delete.
    with signed_in(member) as c:
        assert c.post("/api/account/delete", json={"email": "member@example.test"}).status_code == 200
        assert c.get("/api/auth/me").status_code == 401
    assert rows(owner) == before
    assert not any(rows(member).values())
    with system_session() as db:
        # Children must not stay behind without an activity.
        assert {a for (a,) in db.query(ActivitySample.activity_id)} == {a for (a,) in db.query(Activity.id)}
        assert [r.user_id for r in db.query(RawPayload)] == [owner]
        assert db.query(UserIdentity).count() == 0


# --- the connector ---

TOOLS = {
    "list_activities": {},
    "get_activity": {"activity_id": None},
    "save_activity_review": {"activity_id": None, "review": "mine"},
    "get_overview": {},
    "get_daily_health": {},
    "get_body_metrics": {},
}


def tokens(*user_ids: int) -> list[str]:
    with system_session() as db:
        return [users.new_mcp_token(db, u) for u in user_ids]


def rpc(c: TestClient, token: str, method: str, params: dict) -> dict:
    r = c.post(f"/mcp/{token}/", headers=HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def test_mcp_tools_do_not_reach_other_users(pair):
    from app.main import app

    victim, viewer = pair
    fill(viewer, 1)
    victim_activity = ids(viewer)["activity_id"] + 1
    [token] = tokens(viewer)

    def call_all(c):
        return {name: rpc(c, token, "tools/call", {"name": name, "arguments": {k: v or victim_activity for k, v in args.items()}}) for name, args in TOOLS.items()}

    with TestClient(app) as c:
        assert {t["name"] for t in rpc(c, token, "tools/list", {})["tools"]} == set(TOOLS)
        before = call_all(c)
        fill(victim, 2)
        stored = rows(victim)
        assert ids(victim)["activity_id"] == victim_activity
        assert call_all(c) == before
        assert rows(victim) == stored
    assert before["get_activity"]["isError"] and before["save_activity_review"]["isError"]
    assert "run 1" in json.dumps(before["list_activities"])


def test_concurrent_mcp_calls_keep_users_apart(pair):
    from app.main import app

    fill(pair[0], 1)
    fill(pair[1], 2)
    keys = dict(zip((1, 2), tokens(*pair)))
    barrier = threading.Barrier(8)

    def call(i: int) -> tuple[int, str]:
        n = i % 2 + 1
        barrier.wait(timeout=30)
        return n, json.dumps(rpc(c, keys[n], "tools/call", {"name": "list_activities", "arguments": {}}))

    with TestClient(app) as c, ThreadPoolExecutor(8) as pool:
        for n, answer in pool.map(call, range(80)):
            assert f"run {n}" in answer and f"run {3 - n}" not in answer


def test_disabled_user_loses_access_at_once(pair):
    from app.main import app

    _, member = pair
    [token] = tokens(member)
    with signed_in(member) as c, TestClient(app) as mcp:
        assert c.get("/api/auth/me").status_code == 200
        rpc(mcp, token, "tools/list", {})
        with signed_in(pair[0]) as admin:
            assert admin.patch(f"/api/users/{member}", json={"active": False}).status_code == 200
        assert c.get("/api/auth/me").status_code == 401
        assert mcp.post(f"/mcp/{token}/", headers=HEADERS, json={}).status_code == 404


# --- webhooks and jobs ---


def test_webhook_with_items_of_two_users(client, pair):
    for n, user_id in enumerate(pair, 1):
        with user_session(user_id) as db:
            account = get_account(db)
            account.garmin_user_id, account.connected = f"garmin-{n}", True
            db.commit()
    items = [{"userId": f"garmin-{n}", "calendarDate": str(DAY), "steps": 1000 * n} for n in (1, 2, 3)]
    assert client.post("/garmin/push/hook-secret/dailies", json={"dailies": items}).status_code == 200
    with system_session() as db:
        assert {(d.user_id, d.steps) for d in db.query(DailySummary)} == {(pair[0], 1000), (pair[1], 2000)}
        payloads = {p.user_id: p.body["dailies"] for p in db.query(RawPayload)}
        assert payloads == {pair[0]: [items[0]], pair[1]: [items[1]], None: [items[2]]}
        assert all(p.processed for p in db.query(RawPayload))


def test_each_sync_uses_the_users_own_key(pair, monkeypatch):
    used = []

    class FakeApi:
        def __init__(self, key, **_kwargs):
            used.append(key)

        def close(self):
            pass

    monkeypatch.setattr(personal, "PersonalApi", FakeApi)
    monkeypatch.setattr(personal, "sync", lambda *_a, **_k: (_ for _ in ()).throw(personal.PersonalApiError("stop")))
    with signed_in(pair[0]) as owner, signed_in(pair[1]) as member:
        with user_session(pair[0]) as db:
            personal.save_key(db, "key-of-the-owner")
        # A member without a key must not fall back to someone else's.
        assert member.post("/api/personal/sync", json={}).status_code == 400
        with user_session(pair[1]) as db:
            personal.save_key(db, "key-of-the-member")
        owner.post("/api/personal/sync", json={"days": 1})
        member.post("/api/personal/sync", json={"days": 1})
    assert used == ["key-of-the-owner", "key-of-the-member"]


def test_garmin_account_of_another_user_cannot_be_linked(pair, monkeypatch):
    from app.garmin import oauth

    fill(pair[0], 1)

    def finish(db, code, state):
        get_account(db).garmin_user_id = "garmin-1"
        db.commit()

    monkeypatch.setattr(oauth, "finish_connect", finish)
    with signed_in(pair[1]) as c:
        r = c.get("/garmin/callback", params={"code": "c", "state": "s"})
        assert "already_used_by_another_user" in r.headers["location"]


# --- the session itself ---


def test_every_table_says_who_may_use_it():
    for model in MODELS:
        assert sum(issubclass(model, kind) for kind in (UserOwned, ActivityChild, SystemOnly)) == 1, model
        if issubclass(model, UserOwned) and "user_id" in {c.key for c in model.__mapper__.primary_key}:
            assert issubclass(model, UserKeyed), model


def test_a_session_needs_a_scope(db):
    for kwargs in ({}, {"user_id": 1, "system": True}):
        with pytest.raises(ValueError):
            ScopedSession(**kwargs)


def test_queries_of_every_shape_are_filtered(pair):
    fill(pair[0], 1)
    fill(pair[1], 2)
    other = ids(pair[1])
    with user_session(pair[0]) as db:
        for model in MODELS:
            if issubclass(model, SystemOnly):
                with pytest.raises(PermissionError):
                    db.query(model).all()
                continue
            key = model.__mapper__.primary_key[-1]
            attr = model.__mapper__.get_property_by_column(key).class_attribute
            expected = {ActivitySample: 60, HealthReview: 2, AiMemory: 2}.get(model, 1)
            assert db.query(model).count() == expected, model
            assert len(db.execute(select(attr)).all()) == expected, model  # columns only
            assert db.scalar(select(func.count(attr))) == expected, model  # aggregate
            assert db.scalar(select(func.count()).select_from(model)) == expected, model
            assert db.scalar(select(func.count()).select_from(select(attr).subquery())) == expected, model
        assert db.query(func.sum(DailySummary.steps)).scalar() == 1001
        assert db.query(Sleep.day, DailySummary.steps).join(DailySummary, DailySummary.day == Sleep.day).all() == [(DAY, 1001)]
        assert db.get(DailySummary, DAY).steps == 1001
        assert db.get(Activity, other["activity_id"]) is None
        assert db.get(ActivityReview, other["review_id"]) is None
        assert db.get(Goal, other["goal_id"]) is None


def test_unfiltered_sql_is_refused(pair):
    with user_session(pair[0]) as db:
        for sql in (text("SELECT * FROM sleep"), select(Sleep.__table__), Sleep.__table__.delete()):
            with pytest.raises(PermissionError):
                db.execute(sql)


def test_bulk_changes_are_filtered(pair):
    fill(pair[0], 1)
    fill(pair[1], 2)
    before = rows(pair[1])
    with user_session(pair[0]) as db:
        db.query(DailySummary).update({"steps": 1})
        db.execute(update(ActivityReview).values(text="x"))
        db.query(ActivitySample).delete()
        db.query(Goal).delete()
        db.query(Activity).delete()
        db.commit()
        assert db.query(Activity).count() == 0
        with pytest.raises(RuntimeError, match="insert"):
            db.execute(insert(Goal).values(user_id=pair[1]))
    assert rows(pair[1]) == before


def test_rows_of_another_user_cannot_be_written(pair):
    fill(pair[1], 2)
    other = ids(pair[1])["activity_id"]
    for obj in (Hrv(day=DAY, user_id=pair[1]), ActivityReview(activity_id=other, text="x"), RawPayload(summary_type="x", body={}), User(email="x")):
        with user_session(pair[0]) as db:
            db.add(obj)
            with pytest.raises(PermissionError):
                db.commit()
    with system_session() as system:
        goal = system.query(Goal).filter(Goal.user_id == pair[1]).one()
    for change in (lambda db, g: db.delete(g), lambda db, g: setattr(g, "distance_m", 1)):
        with user_session(pair[0]) as db:
            loaded = db.merge(goal, load=False)
            change(db, loaded)
            with pytest.raises(PermissionError):
                db.commit()
    assert db.user_id == pair[0]


def test_garmin_account_needs_a_user(db):
    with system_session() as system, pytest.raises(RuntimeError):
        get_account(system)
    assert db.query(GarminAccount).count() == 0
