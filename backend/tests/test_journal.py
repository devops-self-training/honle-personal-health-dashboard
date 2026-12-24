from datetime import date, timedelta

from app import claude_data
from app.ingest.normalize import upsert_daily, upsert_sleep
from app.models import JournalEntry

TODAY = date.today()


def test_save_edit_and_delete(authed):
    url = f"/api/journal/{TODAY}"
    r = authed.put(url, json={"tags": ["stress", "alcohol"], "note": " Party "}).json()
    assert (r["tags"], r["note"]) == (["alcohol", "stress"], "Party")
    assert authed.put(url, json={}).json()["tags"] == []  # "Nothing to note" is an entry too.
    assert len(authed.get("/api/journal").json()) == 1
    assert authed.delete(url).status_code == 200
    assert authed.delete(url).status_code == 404


def test_rejects_unknown_tag_and_future_day(authed):
    assert authed.put(f"/api/journal/{TODAY}", json={"tags": ["pizza"]}).status_code == 422
    assert authed.put(f"/api/journal/{TODAY + timedelta(days=3)}", json={}).status_code == 400


def test_effects_use_the_following_night_and_journaled_days_only(authed, db):
    for i in range(1, 21):
        day = TODAY - timedelta(days=i)
        tagged = i % 4 == 0
        if i <= 16:
            db.add(JournalEntry(day=day, tags=["alcohol"] if tagged else [], note=""))
        # Days 17 to 20 have no entry; their low score must not count as "without".
        upsert_sleep(db, day + timedelta(days=1), score=10 if i > 16 else 60 if tagged else 80, duration_s=7 * 3600)
    db.commit()
    effects = {e["tag"]: e for e in authed.get("/api/journal/effects").json()}
    score = next(m for m in effects["alcohol"]["metrics"] if m["metric"] == "sleep_score")
    assert (score["with_tag"], score["without"], score["nights_with"], score["nights_without"]) == (60, 80, 4, 12)
    assert effects["travel"] == {"tag": "travel", "days": 0, "metrics": []}


def test_reviews_get_tags_and_load_but_not_the_note(db):
    upsert_daily(db, TODAY, steps=5000)
    db.add(JournalEntry(day=TODAY, tags=["late_caffeine"], note="private words"))
    db.commit()
    prompt = claude_data.overview_prompt(db, 7)
    assert "late_caffeine" in prompt and "Training load" in prompt and "private words" not in prompt
