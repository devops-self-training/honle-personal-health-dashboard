import string
from datetime import date, datetime, timedelta

import pytest

from app import claude_data
from app.i18n import current_lang, parse_accept_language, tr, use_lang
from app.locales import en, vi
from app.models import Sleep


def fields(text: str) -> set[tuple[str, str]]:
    return {(name, spec) for _, name, spec, _ in string.Formatter().parse(text) if name is not None}


def test_catalogs_have_the_same_keys_and_placeholders():
    assert vi.MESSAGES.keys() == en.MESSAGES.keys()
    for key, text in en.MESSAGES.items():
        assert fields(vi.MESSAGES[key]) == fields(text), key


@pytest.mark.parametrize(
    "header, lang",
    [
        (None, "en"),
        ("", "en"),
        ("vi", "vi"),
        ("vi-VN,vi;q=0.9,en;q=0.8", "vi"),
        ("en-US", "en"),
        ("en-US,en;q=0.9,vi;q=0.8", "en"),
        ("fr-FR,vi;q=0.5", "vi"),
        ("fr", "en"),
        ("vi;q=0", "en"),
        ("de;q=abc", "en"),
    ],
)
def test_parse_accept_language(header, lang):
    assert parse_accept_language(header) == lang


def test_tr_falls_back_to_english_then_key():
    with use_lang("vi"):
        assert tr("admin.too_large") == "Tệp quá lớn"
        assert tr("no.such.key") == "no.such.key"
    with use_lang("xx"):
        assert current_lang.get() == "en"
    assert tr("review.too_long", max_chars=5) == "Review is longer than 5 characters"


def test_error_detail_follows_accept_language(authed):
    future = (date.today() + timedelta(days=5)).isoformat()
    url = f"/api/journal/{future}"
    body = {"tags": [], "note": ""}
    assert authed.put(url, json=body, headers={"Accept-Language": "vi"}).json()["detail"] == "Chỉ ghi được nhật ký cho hôm nay và những ngày trước"
    english = "The journal is for today and past days"
    assert authed.put(url, json=body).json()["detail"] == english
    assert authed.put(url, json=body, headers={"Accept-Language": "en-US"}).json()["detail"] == english
    assert authed.put(url, json=body, headers={"Accept-Language": "ja"}).json()["detail"] == english
    r = authed.get(f"/api/sleep/night/{date.today()}", headers={"Accept-Language": "vi"})
    assert r.status_code == 404
    assert r.json()["detail"] == "Đêm này không có dữ liệu giấc ngủ"


def test_sign_in_error_in_vietnamese(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}, headers={"Accept-Language": "vi"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Sai tên đăng nhập hoặc mật khẩu"


def test_sleep_insights_in_vietnamese(authed, db):
    today = date.today()
    for i in range(7):
        day = today - timedelta(days=i)
        start = datetime.combine(day - timedelta(days=1), datetime.min.time()) + timedelta(hours=23)
        db.add(Sleep(day=day, start_time=start, end_time=start + timedelta(hours=6.5), tz_offset_s=0, duration_s=6.5 * 3600))
    db.commit()

    vi_debt = next(i for i in authed.get("/api/sleep/insights", headers={"Accept-Language": "vi"}).json() if i["id"] == "sleep_debt")
    assert vi_debt["level"] == "warn"
    assert vi_debt["title"] == "Tuần này bạn ngủ thiếu 10,5 giờ"
    assert vi_debt["detail"].startswith("Trung bình bạn ngủ 6,5 giờ mỗi đêm, trong khi mục tiêu là 8 giờ.")

    en_debt = next(i for i in authed.get("/api/sleep/insights").json() if i["id"] == "sleep_debt")
    assert en_debt["title"] == "Sleep debt: 10.5 h this week"
    assert en_debt["detail"].startswith("You averaged 6.5 h against a 8 h target.")
    assert en_debt["numbers"] == vi_debt["numbers"]


def test_ai_review_format_follows_language():
    assert claude_data.ai_activity_format() == claude_data.AI_ACTIVITY_FORMAT
    assert claude_data.ai_overview_format() == claude_data.AI_OVERVIEW_FORMAT
    assert claude_data.ai_language_note() == ""
    with use_lang("vi"):
        assert "### Nhịp tim" in claude_data.ai_activity_format()
        assert "Vietnamese" in claude_data.ai_activity_format()
        assert "### Giấc ngủ" in claude_data.ai_overview_format()
        assert "Vietnamese" in claude_data.ai_language_note()


def test_background_job_uses_the_request_language(db):
    from app.garmin import personal
    from app.models import Job

    job = Job(kind="sync", detail="")
    db.add(job)
    db.commit()
    personal.run_sync_job(job.id, db.user_id, 2, "vi")
    db.expire_all()
    assert db.get(Job, job.id).detail == "Chưa lưu Garmin Personal API key"
    assert current_lang.get() == "en"
