"""Compact, JSON-safe views of the user's data for Claude.

Used two ways, both with the user's own claude.ai login (no API key):
- "Copy for Claude": `activity_prompt` / `overview_prompt` build a Markdown
  block the user pastes into claude.ai.
- The MCP connector (app/mcp_server.py) exposes the same functions as tools.

Values are rounded and long series are summarised, so the text stays small.
"""

import math
import statistics
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app import clock, user_settings
from app.i18n import current_lang, tr
from app.ingest.normalize import utc_now
from app.insights import sleep as sleep_insights
from app.insights import training
from app.models import (
    Activity,
    ActivityReview,
    ActivitySample,
    BodyComp,
    DailySummary,
    Hrv,
    JournalEntry,
    Sleep,
    UserMetrics,
)

MAX_SPLITS = 60
MAX_REVIEW_CHARS = 20000
COMPARE_RECENT = 8


def _r(v, digits=1):
    return None if v is None else round(float(v), digits)


def _pace(seconds_per_km: float | None) -> str | None:
    if not seconds_per_km or not math.isfinite(seconds_per_km):
        return None
    m, s = divmod(round(seconds_per_km), 60)
    return f"{m}:{s:02d}/km"


def _mean(values):
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def _haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def activity_summary(a: Activity) -> dict:
    local = a.start_time + timedelta(seconds=a.tz_offset_s or 0)
    pace = (a.duration_s / (a.distance_m / 1000)) if a.duration_s and a.distance_m else None
    return {
        "id": a.id,
        "name": a.name,
        "type": a.activity_type,
        "start_local": local.isoformat(timespec="minutes"),
        "distance_km": _r((a.distance_m or 0) / 1000, 2) if a.distance_m else None,
        "duration_min": _r((a.duration_s or 0) / 60),
        "avg_pace": _pace(pace) if a.activity_type in ("running", "walking", "hiking", "trail_running", "treadmill_running") else None,
        "avg_speed_kmh": _r(a.avg_speed_mps * 3.6) if a.avg_speed_mps else None,
        "avg_hr": _r(a.avg_hr, 0),
        "max_hr": _r(a.max_hr, 0),
        "elevation_gain_m": _r(a.elevation_gain_m, 0),
        "calories": _r(a.calories, 0),
        "training_effect": _r(a.training_effect),
    }


def _step_m(prev: ActivitySample, cur: ActivitySample) -> float:
    """Metres between two samples: from GPS, or from speed where there is no position."""
    if None not in (prev.lat, prev.lon, cur.lat, cur.lon):
        return _haversine_m(prev.lat, prev.lon, cur.lat, cur.lon)
    return (cur.speed_mps or 0.0) * (cur.ts - prev.ts).total_seconds()


def _climb_m(start: ActivitySample, end: ActivitySample) -> float | None:
    if start.altitude_m is None or end.altitude_m is None:
        return None
    return end.altitude_m - start.altitude_m


def _splits(a: Activity) -> list[dict]:
    """Per-km splits from GPS samples (time, pace, avg HR, elevation change)."""
    samples = [s for s in a.samples if s.ts is not None]
    if len(samples) < 2:
        return []
    splits, dist, split_start, hrs = [], 0.0, samples[0], []
    for prev, cur in zip(samples, samples[1:]):
        dist += _step_m(prev, cur)
        if cur.hr:
            hrs.append(cur.hr)
        if dist >= 1000 * (len(splits) + 1):
            secs = (cur.ts - split_start.ts).total_seconds()
            splits.append({"km": len(splits) + 1, "time_s": round(secs), "pace": _pace(secs), "avg_hr": _r(_mean(hrs), 0), "elev_change_m": _r(_climb_m(split_start, cur), 0)})
            split_start, hrs = cur, []
            if len(splits) >= MAX_SPLITS:
                break
    return splits


def _zones(a: Activity, max_hr: float) -> list[dict]:
    zones = user_settings.hr_zones(max_hr)
    secs = [0.0] * len(zones)
    for prev, cur in zip(a.samples, a.samples[1:]):
        if cur.hr is None:
            continue
        dt = min((cur.ts - prev.ts).total_seconds(), 30)
        for i, (_, lo, hi) in enumerate(zones):
            if lo <= cur.hr < hi:
                secs[i] += dt
                break
    total = sum(secs) or 1
    return [{"zone": z, "bpm": f"{round(lo)}-{round(hi) if i < 4 else 'max'}", "minutes": _r(s / 60), "pct": round(100 * s / total)} for i, ((z, lo, hi), s) in enumerate(zip(zones, secs))]


def _hr_drift(a: Activity) -> float | None:
    """Avg HR of the second half minus the first half (cardiac drift, bpm)."""
    hrs = [s.hr for s in a.samples if s.hr]
    if len(hrs) < 20:
        return None
    half = len(hrs) // 2
    return _r(statistics.fmean(hrs[half:]) - statistics.fmean(hrs[:half]))


def _day_context(db: Session, day: date) -> dict:
    sleep = db.get(Sleep, day)
    daily = db.get(DailySummary, day)
    hrv = db.get(Hrv, day)
    return {
        "sleep_before_h": _r(sleep.duration_s / 3600) if sleep and sleep.duration_s else None,
        "sleep_score": _r(sleep.score, 0) if sleep else None,
        "hrv_last_night_ms": _r(hrv.last_night_avg, 0) if hrv else None,
        "hrv_status": hrv.status if hrv else None,
        "resting_hr": _r(daily.resting_hr, 0) if daily else None,
        "body_battery_high": _r(daily.body_battery_high, 0) if daily else None,
    }


def activity_detail(db: Session, activity_id: int) -> dict | None:
    a = db.get(Activity, activity_id)
    if not a:
        return None
    settings = user_settings.get_all(db)
    local_day = (a.start_time + timedelta(seconds=a.tz_offset_s or 0)).date()
    recent = (
        db.query(Activity)
        .filter(Activity.activity_type == a.activity_type, Activity.start_time < a.start_time)
        .order_by(Activity.start_time.desc())
        .limit(COMPARE_RECENT)
        .all()
    )
    return {
        "activity": activity_summary(a),
        "splits_per_km": _splits(a),
        "hr_zones": _zones(a, settings["max_hr"]) if any(s.hr for s in a.samples) else [],
        "hr_drift_bpm": _hr_drift(a),
        "readiness_that_day": _day_context(db, local_day),
        "previous_same_type": [activity_summary(r) for r in recent],
        "athlete": {"max_hr": settings["max_hr"], "resting_hr_setting": settings["resting_hr"]},
        "saved_reviews": [{"created_at": r.created_at.isoformat(timespec="minutes") if r.created_at else None, "source": r.source, "text": r.text} for r in a.reviews[:3]],
    }


def save_review(db: Session, activity_id: int, text: str, source: str) -> ActivityReview:
    text = (text or "").strip()
    if not text:
        raise ValueError(tr("review.empty"))
    if len(text) > MAX_REVIEW_CHARS:
        raise ValueError(tr("review.too_long", max_chars=MAX_REVIEW_CHARS))
    if db.get(Activity, activity_id) is None:
        raise LookupError(f"No activity with id {activity_id}")
    review = ActivityReview(activity_id=activity_id, text=text, source=source)
    db.add(review)
    db.commit()
    return review


def list_activities(db: Session, days: int = 30, activity_type: str | None = None, limit: int = 50) -> list[dict]:
    since = utc_now() - timedelta(days=days)
    q = db.query(Activity).filter(Activity.start_time >= since)
    if activity_type:
        q = q.filter(Activity.activity_type == activity_type)
    return [activity_summary(a) for a in q.order_by(Activity.start_time.desc()).limit(limit)]


def _pct(part: float | None, whole: float | None) -> int | None:
    return round(100 * part / whole) if part and whole else None


def daily_rows(db: Session, days: int = 30) -> list[dict]:
    since = clock.today() - timedelta(days=days - 1)
    sleeps = {s.day: s for s in db.query(Sleep).filter(Sleep.day >= since)}
    hrvs = {h.day: h for h in db.query(Hrv).filter(Hrv.day >= since)}
    dailies = {d.day: d for d in db.query(DailySummary).filter(DailySummary.day >= since)}
    journal = {j.day: j.tags for j in db.query(JournalEntry).filter(JournalEntry.day >= since)}
    rows = []
    for day in sorted(set(sleeps) | set(hrvs) | set(dailies)):
        # Empty rows stand in for missing ones, so every field reads as None. They are never saved.
        d, s, h = dailies.get(day) or DailySummary(), sleeps.get(day) or Sleep(), hrvs.get(day) or Hrv()
        rows.append(
            {
                "day": day.isoformat(),
                "steps": d.steps,
                "resting_hr": _r(d.resting_hr, 0),
                "stress_avg": _r(d.stress_avg, 0),
                "body_battery_high": _r(d.body_battery_high, 0),
                "body_battery_low": _r(d.body_battery_low, 0),
                "intensity_min": _r(d.intensity_minutes, 0),
                "sleep_h": _r(s.duration_s / 3600) if s.duration_s else None,
                "sleep_score": _r(s.score, 0),
                "deep_pct": _pct(s.deep_s, s.duration_s),
                "rem_pct": _pct(s.rem_s, s.duration_s),
                "bedtime": (s.start_time + timedelta(seconds=s.tz_offset_s)).strftime("%H:%M") if s.start_time else None,
                "hrv_ms": _r(h.last_night_avg, 0),
                "hrv_status": h.status,
                # None: no journal entry. "none": the user noted that nothing special happened.
                "journal": (", ".join(journal[day]) or "none") if day in journal else None,
            }
        )
    return rows


def body_metrics(db: Session, days: int = 365) -> dict:
    since = clock.today() - timedelta(days=days)
    weights = db.query(BodyComp).filter(BodyComp.measured_at >= datetime.combine(since, datetime.min.time())).order_by(BodyComp.measured_at).all()
    metrics = db.query(UserMetrics).filter(UserMetrics.day >= since).order_by(UserMetrics.day).all()
    return {
        "weight": [{"date": w.measured_at.date().isoformat(), "kg": _r(w.weight_kg), "body_fat_pct": _r(w.body_fat_pct)} for w in weights],
        "vo2max": [{"date": m.day.isoformat(), "vo2max": _r(m.vo2max)} for m in metrics if m.vo2max is not None],
        "fitness_age": next((_r(m.fitness_age) for m in reversed(metrics) if m.fitness_age is not None), None),
    }


def overview(db: Session, days: int = 30) -> dict:
    rows = daily_rows(db, days)
    acts = list_activities(db, days, limit=200)

    def avg(key, subset):
        return _r(_mean(r[key] for r in subset))

    half = len(rows) // 2
    first, second = rows[:half], rows[half:]
    keys = ["resting_hr", "hrv_ms", "sleep_h", "sleep_score", "stress_avg", "body_battery_high", "steps"]
    since = clock.today() - timedelta(days=60)
    insights = sleep_insights.build(
        db.query(Sleep).filter(Sleep.day >= since).order_by(Sleep.day).all(),
        db.query(DailySummary).filter(DailySummary.day >= since).all(),
        db.query(Hrv).filter(Hrv.day >= since).all(),
        db.query(Activity).filter(Activity.start_time >= datetime.combine(since, datetime.min.time())).all(),
        user_settings.get_all(db),
    )
    by_type: dict[str, dict] = {}
    for a in acts:
        t = by_type.setdefault(a["type"], {"count": 0, "distance_km": 0.0, "duration_min": 0.0})
        t["count"] += 1
        t["distance_km"] = round(t["distance_km"] + (a["distance_km"] or 0), 2)
        t["duration_min"] = round(t["duration_min"] + (a["duration_min"] or 0), 1)
    return {
        "period_days": days,
        "averages": {k: avg(k, rows) for k in keys},
        "trend_first_half_vs_second_half": {k: {"first": avg(k, first), "second": avg(k, second)} for k in keys} if half >= 3 else None,
        "training_by_type": by_type,
        "training_load": training.current(training.load(db, days=1)),
        "rule_based_sleep_flags": [{"title": i["title"], "level": i["level"], "numbers": i["numbers"]} for i in insights],
        "daily": rows,
        "activities": acts,
        "body": body_metrics(db, max(days, 90)),
    }


# --- "Copy for Claude" prompts ---

ACTIVITY_INSTRUCTIONS = """You are an experienced endurance coach. Review this workout from my Garmin data.
Cover: pacing (splits, fade or negative split), heart-rate zones and drift, effort versus my recent sessions of the same type, how my readiness that day (sleep, HRV, resting HR) may have affected it, and 2-3 concrete suggestions for the next sessions.
Be specific and use the numbers. Keep it under 300 words. Note when data is missing instead of guessing."""

OVERVIEW_INSTRUCTIONS = """You are a coach and sleep/recovery analyst. Review my Garmin measurements for this period.
Cover: recovery trend (resting HR, HRV, Body Battery), sleep (duration, score, consistency, deep/REM), stress, training load and balance across activity types, and how training and sleep relate.
Give the 3 most important observations and 3 concrete actions for the next 1-2 weeks. Use the numbers; say when data is missing. This is not medical advice; flag anything worth checking with a doctor."""


# Extra layout rules for in-app reviews (Workers AI), so answers are short and scannable on screen.
AI_ACTIVITY_FORMAT = """
## Answer format
Write Markdown in exactly this layout, with no intro or closing lines:

**Verdict:** one sentence on how the session went.

### Pacing
### Heart rate
### Readiness
(under each heading: 1-3 bullets, each under 20 words)

### Next sessions
1. to 3. numbered, concrete actions, each under 20 words.

Bold the key numbers (for example **6:59/km**, **170 bpm**). No tables. Under 200 words in total."""

AI_OVERVIEW_FORMAT = """
## Answer format
Write Markdown in exactly this layout, with no intro or closing lines:

**Verdict:** one sentence on the overall trend.

### Sleep
### Recovery
### Training
(under each heading: 1-3 bullets, each under 20 words)

### Next 1-2 weeks
1. to 3. numbered, concrete actions, each under 20 words.

### Check with a doctor
Only if something is worth checking; otherwise leave this section out.

Bold the key numbers (for example **5.6 h**, **HRV 52 ms**). No tables. Under 300 words in total."""

# The same layouts with Vietnamese headings, used when the request asks for Vietnamese.
AI_ACTIVITY_FORMAT_VI = """
## Answer format
Write Markdown in exactly this layout, with no intro or closing lines:

**Nhận xét chung:** one sentence on how the session went.

### Pace
### Nhịp tim
### Mức độ hồi phục
(under each heading: 1-3 bullets, each under 20 words)

### Buổi tập tiếp theo
1. to 3. numbered, concrete actions, each under 20 words.

Bold the key numbers (for example **6:59/km**, **170 bpm**). No tables. Under 200 words in total."""

AI_OVERVIEW_FORMAT_VI = """
## Answer format
Write Markdown in exactly this layout, with no intro or closing lines:

**Nhận xét chung:** one sentence on the overall trend.

### Giấc ngủ
### Hồi phục
### Tập luyện
(under each heading: 1-3 bullets, each under 20 words)

### 1-2 tuần tới
1. to 3. numbered, concrete actions, each under 20 words.

### Nên hỏi bác sĩ
Only if something is worth checking; otherwise leave this section out.

Bold the key numbers (for example **5.6 h**, **HRV 52 ms**). No tables. Under 300 words in total."""

AI_LANGUAGE_NOTE_VI = """

## Language
Write the whole review in Vietnamese (tiếng Việt, with full diacritics), using exactly the Vietnamese headings given above.
Write the way a friendly Vietnamese running coach would speak to the reader: call them "bạn", use short everyday sentences, and do not translate English phrases word for word.
Keep units and abbreviations such as h, km, bpm, ms, HRV and REM as they are.
If a memory update is requested, keep the <memory> and </memory> tags exactly as written."""


def ai_activity_format() -> str:
    """Layout rules for an in-app workout review, in the request's language."""
    return AI_ACTIVITY_FORMAT_VI + AI_LANGUAGE_NOTE_VI if current_lang.get() == "vi" else AI_ACTIVITY_FORMAT


def ai_overview_format() -> str:
    """Layout rules for an in-app health or sleep review; add ai_language_note() after the memory rules."""
    return AI_OVERVIEW_FORMAT_VI if current_lang.get() == "vi" else AI_OVERVIEW_FORMAT


def ai_language_note() -> str:
    """The instruction to answer in the request's language; empty for English."""
    return AI_LANGUAGE_NOTE_VI if current_lang.get() == "vi" else ""


def _md_table(rows: list[dict], columns: list[str]) -> str:
    if not rows:
        return "_none_"
    head = "| " + " | ".join(columns) + " |\n|" + "---|" * len(columns)
    body = "\n".join("| " + " | ".join("" if r.get(c) is None else str(r.get(c)) for c in columns) + " |" for r in rows)
    return head + "\n" + body


def activity_prompt(db: Session, activity_id: int) -> str | None:
    d = activity_detail(db, activity_id)
    if not d:
        return None
    a = d["activity"]
    lines = [
        ACTIVITY_INSTRUCTIONS,
        "",
        f"## Workout: {a['name'] or a['type']} ({a['type']}), {a['start_local']}",
        _md_table([a], ["distance_km", "duration_min", "avg_pace", "avg_speed_kmh", "avg_hr", "max_hr", "elevation_gain_m", "calories", "training_effect"]),
        f"\nHR drift (2nd half minus 1st half): {d['hr_drift_bpm']} bpm. Athlete max HR setting: {d['athlete']['max_hr']:.0f}.",
        "\n## Splits per km",
        _md_table(d["splits_per_km"], ["km", "pace", "avg_hr", "elev_change_m"]),
        "\n## Time in HR zones",
        _md_table(d["hr_zones"], ["zone", "bpm", "minutes", "pct"]),
        "\n## Readiness that day",
        _md_table([d["readiness_that_day"]], list(d["readiness_that_day"].keys())),
        f"\n## Previous {a['type']} sessions (newest first)",
        _md_table(d["previous_same_type"], ["start_local", "distance_km", "duration_min", "avg_pace", "avg_hr", "training_effect"]),
    ]
    return "\n".join(lines)


def overview_prompt(db: Session, days: int = 30) -> str:
    o = overview(db, days)
    lines = [
        OVERVIEW_INSTRUCTIONS,
        "",
        f"## Period: last {days} days (to {clock.today().isoformat()})",
        "### Averages",
        _md_table([o["averages"]], list(o["averages"].keys())),
    ]
    if o["trend_first_half_vs_second_half"]:
        t = o["trend_first_half_vs_second_half"]
        lines += ["\n### First half vs second half", _md_table([{"metric": k, **v} for k, v in t.items()], ["metric", "first", "second"])]
    lines += [
        "\n### Training by type",
        _md_table([{"type": k, **v} for k, v in o["training_by_type"].items()], ["type", "count", "distance_km", "duration_min"]),
        "\n### Training load (heart-rate based; week = last 7 days, usual week = average of the last 28 days)",
        _md_table([o["training_load"]], ["as_of", "week", "usual_week", "ratio", "status"]),
        "\n### Rule-based sleep flags from the app",
        "\n".join(f"- [{f['level']}] {f['title']} {f['numbers']}" for f in o["rule_based_sleep_flags"]) or "_none_",
        "\n### Daily data (journal tags describe the day; they can affect the following night)",
        _md_table(o["daily"], ["day", "steps", "resting_hr", "hrv_ms", "hrv_status", "sleep_h", "sleep_score", "deep_pct", "rem_pct", "bedtime", "stress_avg", "body_battery_high", "intensity_min", "journal"]),
        "\n### Activities",
        _md_table(o["activities"], ["start_local", "type", "distance_km", "duration_min", "avg_pace", "avg_hr", "training_effect"]),
        "\n### Body",
        f"Latest weight: {o['body']['weight'][-1] if o['body']['weight'] else 'n/a'}; VO2max: {o['body']['vo2max'][-1] if o['body']['vo2max'] else 'n/a'}; fitness age: {o['body']['fitness_age']}",
    ]
    return "\n".join(lines)
