from contextlib import contextmanager
from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient

from app import claude_data
from app.ingest.normalize import upsert_activity, upsert_daily, upsert_hrv, upsert_sleep, utc_now

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def seed(db):
    start = utc_now().replace(microsecond=0) - timedelta(days=1)
    # 3 km due north at ~5:00/km (about 0.00899 deg latitude per km), HR rising.
    samples = [
        dict(ts=start + timedelta(seconds=i), lat=10.0 + i * (0.00899 / 300), lon=106.0, hr=140 + i // 60, altitude_m=10 + i / 100)
        for i in range(0, 901)
    ]
    act = upsert_activity(db, start, samples=samples, activity_type="running", name="Easy run", distance_m=3000, duration_s=900, avg_hr=147, tz_offset_s=7 * 3600)
    upsert_activity(db, start - timedelta(days=3), activity_type="running", distance_m=5000, duration_s=1600, avg_hr=150)
    for i in range(14):
        day = date.today() - timedelta(days=i)
        upsert_daily(db, day, steps=9000, resting_hr=55 + (i < 7), stress_avg=30)
        upsert_sleep(db, day, duration_s=7 * 3600, score=70, deep_s=4000, rem_s=5000, start_time=datetime.combine(day, datetime.min.time()) - timedelta(hours=1), tz_offset_s=0)
        upsert_hrv(db, day, last_night_avg=55, status="BALANCED")
    db.commit()
    return act.id


def test_activity_detail_splits_and_zones(db):
    detail = claude_data.activity_detail(db, seed(db))
    splits = detail["splits_per_km"]
    assert [s["km"] for s in splits] == [1, 2] or len(splits) == 3
    assert splits[0]["pace"] in ("4:59/km", "5:00/km", "5:01/km")
    assert detail["hr_drift_bpm"] > 0
    assert sum(z["pct"] for z in detail["hr_zones"]) in (99, 100, 101)
    assert detail["previous_same_type"][0]["distance_km"] == 5.0
    assert detail["readiness_that_day"]["hrv_status"] == "BALANCED"


def test_prompt_endpoints(authed, db):
    act_id = seed(db)
    text = authed.get(f"/api/claude/activity/{act_id}").json()["text"]
    assert "endurance coach" in text and "Splits per km" in text and "| 1 |" in text
    assert authed.get("/api/claude/activity/999").status_code == 404
    ov = authed.get("/api/claude/overview?days=14").json()["text"]
    assert "Daily data" in ov and "BALANCED" in ov


def test_connector_token(authed):
    call = {"headers": HEADERS, "json": {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}}
    assert authed.get("/api/claude/connector").json() == {"enabled": False}
    first = authed.post("/api/claude/connector").json()["url"].removeprefix("https://example.test")
    second = authed.post("/api/claude/connector").json()["url"].removeprefix("https://example.test")
    # The URL is shown only once: later requests say only that a connector exists.
    assert authed.get("/api/claude/connector").json() == {"enabled": True}
    from app.main import app

    with TestClient(app) as c:
        assert c.post(first, **call).status_code == 404  # replaced
        assert c.post(second, **call).status_code == 200
        authed.delete("/api/claude/connector")
        assert c.post(second, **call).status_code == 404
        assert c.post("/mcp/", **call).status_code == 404


def test_prompt_requires_login(client):
    assert client.get("/api/claude/overview").status_code == 401


def rpc(c, method, params=None, id_=1):
    r = c.post(c.mcp_path, headers=HEADERS, json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})
    assert r.status_code == 200, r.text
    return r.json()


@contextmanager
def mcp_client(db):
    from app import users
    from app.db import system_session
    from app.main import app

    with system_session() as system:
        token = users.new_mcp_token(system, db.user_id)
    with TestClient(app) as c:
        c.mcp_path = f"/mcp/{token}/"
        yield c


def test_mcp_connector(db):
    act_id = seed(db)
    with mcp_client(db) as c:
        init = rpc(c, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
        assert init["result"]["serverInfo"]["name"] == "garmin-dashboard"
        tools = {t["name"]: t for t in rpc(c, "tools/list")["result"]["tools"]}
        assert set(tools) == {"list_activities", "get_activity", "save_activity_review", "get_overview", "get_daily_health", "get_body_metrics"}
        assert all(t["annotations"]["readOnlyHint"] for n, t in tools.items() if n != "save_activity_review")
        res = rpc(c, "tools/call", {"name": "get_activity", "arguments": {"activity_id": act_id}})["result"]
        assert not res.get("isError") and "splits_per_km" in res["content"][0]["text"]
        res = rpc(c, "tools/call", {"name": "list_activities", "arguments": {"days": 30}})["result"]
        assert "Easy run" in res["content"][0]["text"]
        # Wrong secret: not found.
        assert c.post("/mcp/wrong/", headers=HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code == 404


def test_review_endpoints(authed, db):
    act_id = seed(db)
    assert authed.get(f"/api/claude/activity/{act_id}/reviews").json() == []
    r = authed.post(f"/api/claude/activity/{act_id}/reviews", json={"text": "  Good aerobic run. Slow down km 1.  "})
    assert r.status_code == 200 and r.json()["text"] == "Good aerobic run. Slow down km 1." and r.json()["source"] == "pasted"
    assert authed.post(f"/api/claude/activity/{act_id}/reviews", json={"text": "   "}).status_code == 400
    assert authed.post("/api/claude/activity/999/reviews", json={"text": "x"}).status_code == 404
    reviews = authed.get(f"/api/claude/activity/{act_id}/reviews").json()
    assert len(reviews) == 1
    assert authed.delete(f"/api/claude/reviews/{reviews[0]['id']}").status_code == 200
    assert authed.get(f"/api/claude/activity/{act_id}/reviews").json() == []


def test_mcp_save_review(db):
    act_id = seed(db)
    with mcp_client(db) as c:
        res = rpc(c, "tools/call", {"name": "save_activity_review", "arguments": {"activity_id": act_id, "review": "## Review\\nSolid run."}})["result"]
        assert not res.get("isError"), res
        res = rpc(c, "tools/call", {"name": "save_activity_review", "arguments": {"activity_id": 999, "review": "x"}})["result"]
        assert res.get("isError")
        detail = rpc(c, "tools/call", {"name": "get_activity", "arguments": {"activity_id": act_id}})["result"]
        assert "Solid run." in detail["content"][0]["text"] and '"source": "claude"' in detail["content"][0]["text"]


def test_workers_ai_reviews(authed, db, monkeypatch):
    from app import ai_memory, workers_ai
    from app.config import get_settings

    act_id = seed(db)
    assert authed.get("/api/claude/ai").json() == {"available": False, "enabled": False, "model": None}
    assert authed.post(f"/api/claude/activity/{act_id}/ai-review").status_code == 502

    monkeypatch.setenv("CF_ACCOUNT_ID", "acct123")
    monkeypatch.setenv("CF_API_TOKEN", "test-token")
    get_settings.cache_clear()
    sent = []

    def fake_post(url, json, timeout, headers):
        sent.append((url, json, headers))
        import httpx

        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "  Solid easy run.  "}}]})

    monkeypatch.setattr(workers_ai.httpx, "post", fake_post)
    assert authed.get("/api/claude/ai").json() == {"available": True, "enabled": True, "model": "@cf/zai-org/glm-4.7-flash"}

    r = authed.post(f"/api/claude/activity/{act_id}/ai-review").json()
    assert r["text"] == "Solid easy run." and r["source"] == "workers_ai"
    assert sent[0][0] == "https://api.cloudflare.com/client/v4/accounts/acct123/ai/v1/chat/completions"
    assert sent[0][1]["model"] == "@cf/zai-org/glm-4.7-flash"
    assert "Splits per km" in sent[0][1]["messages"][0]["content"]
    assert sent[0][1]["messages"][0]["content"].endswith(claude_data.AI_ACTIVITY_FORMAT)
    assert sent[0][2] == {"Authorization": "Bearer test-token"}
    assert authed.get(f"/api/claude/activity/{act_id}/reviews").json()[0]["source"] == "workers_ai"

    ov = authed.post("/api/claude/overview/ai-review?days=14").json()
    assert ov["text"] == "Solid easy run." and "Daily data" in sent[1][1]["messages"][0]["content"]
    assert ov["kind"] == "health" and ov["days"] == 14 and ov["model"] == "@cf/zai-org/glm-4.7-flash"
    sleep = authed.post("/api/claude/overview/ai-review?days=30&kind=sleep").json()
    assert sleep["kind"] == "sleep"
    assert authed.post("/api/claude/overview/ai-review?kind=other").status_code == 422
    assert [r["id"] for r in authed.get("/api/claude/overview/reviews").json()] == [ov["id"]]
    assert [r["id"] for r in authed.get("/api/claude/overview/reviews?kind=sleep").json()] == [sleep["id"]]
    assert authed.delete(f"/api/claude/overview/reviews/{sleep['id']}").json() == {"ok": True}
    assert authed.get("/api/claude/overview/reviews?kind=sleep").json() == []
    assert authed.delete(f"/api/claude/overview/reviews/{sleep['id']}").status_code == 404
    assert sent[1][1]["messages"][0]["content"].endswith(claude_data.AI_OVERVIEW_FORMAT + ai_memory.MEMORY_FORMAT)
    assert authed.post("/api/claude/activity/999/ai-review").status_code == 404

    import httpx

    monkeypatch.setattr(
        workers_ai.httpx, "post", lambda *a, **k: httpx.Response(429, json={"success": False, "errors": [{"code": 3036, "message": "daily free allocation used"}]})
    )
    detail = authed.post("/api/claude/overview/ai-review").json()["detail"]
    assert "429" in detail and "daily free allocation used" in detail

    monkeypatch.setattr(workers_ai.httpx, "post", lambda *a, **k: httpx.Response(200, json={"choices": [{"message": {"content": None}}]}))
    assert "empty answer" in authed.post("/api/claude/overview/ai-review").json()["detail"]

    monkeypatch.setattr(workers_ai.httpx, "post", lambda *a, **k: httpx_error())
    assert "Could not reach Workers AI" in authed.post("/api/claude/overview/ai-review").json()["detail"]


def httpx_error():
    import httpx

    raise httpx.ConnectError("refused")


def test_sleep_review_memory(authed, db, monkeypatch):
    import httpx

    from app import workers_ai
    from app.config import get_settings

    seed(db)
    monkeypatch.setenv("CF_ACCOUNT_ID", "acct123")
    monkeypatch.setenv("CF_API_TOKEN", "test-token")
    get_settings.cache_clear()
    prompts = []
    answers = iter([
        "**Verdict:** short sleep.\n\n<memory>\n- Usual sleep **7 h**, bedtime 23:00.\n</memory>",
        "**Verdict:** better.\n<MEMORY>- Usual sleep 7.5 h.</MEMORY>",
        "**Verdict:** cut off.\n<memory>- partial",
    ])

    def fake_post(url, json, timeout, headers):
        prompts.append(json["messages"][0]["content"])
        return httpx.Response(200, json={"choices": [{"message": {"content": next(answers)}}]})

    monkeypatch.setattr(workers_ai.httpx, "post", fake_post)
    assert authed.get("/api/claude/memory?kind=sleep").json()["memory"] == ""
    put = authed.put("/api/claude/memory?kind=sleep", json={"notes": "Night shifts on Mondays."}).json()
    assert put["notes"] == "Night shifts on Mondays." and put["memory"] == ""

    first = authed.post("/api/claude/overview/ai-review?days=14&kind=sleep").json()
    assert first["text"] == "**Verdict:** short sleep."
    assert "Night shifts on Mondays." in prompts[0] and "first review" not in prompts[0] and "previous review" not in prompts[0]
    mem = authed.get("/api/claude/memory?kind=sleep").json()
    assert mem == {**mem, "notes": "Night shifts on Mondays.", "memory": "- Usual sleep **7 h**, bedtime 23:00."}

    second = authed.post("/api/claude/overview/ai-review?days=14&kind=sleep").json()
    assert second["text"] == "**Verdict:** better."
    assert "Usual sleep **7 h**" in prompts[1] and "Your previous review" in prompts[1] and "short sleep." in prompts[1]
    assert authed.get("/api/claude/memory?kind=sleep").json()["memory"] == "- Usual sleep 7.5 h."

    third = authed.post("/api/claude/overview/ai-review?days=14&kind=sleep").json()
    assert third["text"] == "**Verdict:** cut off."
    assert authed.get("/api/claude/memory?kind=sleep").json()["memory"] == "- Usual sleep 7.5 h."

    # Health reviews keep their own profile.
    assert authed.get("/api/claude/memory?kind=health").json()["notes"] == ""
    assert authed.delete("/api/claude/memory?kind=sleep").json() == {"ok": True}
    assert authed.get("/api/claude/memory?kind=sleep").json()["notes"] == ""
    assert len(authed.get("/api/claude/overview/reviews?kind=sleep").json()) == 3


def test_memory_split():
    from app.ai_memory import split

    assert split("Review only.") == ("Review only.", None)
    assert split("A\n<memory> x </memory>\nB") == ("A\n\nB", "x")
    assert split("A <memory></memory>") == ("A", None)
