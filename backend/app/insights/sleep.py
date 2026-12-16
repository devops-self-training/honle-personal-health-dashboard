"""Rule-based sleep recommendations.

Every rule returns the numbers that triggered it, so the user can judge the
advice. Thresholds are general sleep-hygiene guidance, not medical advice.
"""

import statistics
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta

from app.models import Activity, Hrv, Sleep, DailySummary

DEEP_MIN_SHARE = 0.13
REM_MIN_SHARE = 0.18
INCONSISTENT_BEDTIME_MIN = 60
DEBT_WARN_H = 3.0
LATE_WORKOUT_WINDOW = timedelta(hours=3)


@dataclass
class Insight:
    id: str
    level: str  # good | info | warn
    title: str
    detail: str
    numbers: dict = field(default_factory=dict)


def _local(utc: datetime | None, offset: int) -> datetime | None:
    return utc + timedelta(seconds=offset) if utc else None


def _clock_minutes(dt: datetime, pivot_hour: int = 12) -> float:
    """Minutes since midnight, with times before `pivot_hour` pushed past 24:00 so
    bedtimes of 23:30 and 00:30 average to 00:00, not 12:00."""
    minutes = dt.hour * 60 + dt.minute
    return minutes + 1440 if dt.hour < pivot_hour else minutes


def _fmt_clock(minutes: float) -> str:
    minutes = int(round(minutes)) % 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _mean(values):
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def sleep_debt(sleeps: list[Sleep], target_h: float, today: date) -> Insight | None:
    recent = [s for s in sleeps if s.duration_s and today - timedelta(days=7) < s.day <= today]
    if len(recent) < 3:
        return None
    avg_h = _mean(s.duration_s for s in recent) / 3600
    debt_h = sum(target_h - s.duration_s / 3600 for s in recent)
    numbers = {"nights": len(recent), "avg_hours": round(avg_h, 2), "target_hours": target_h, "debt_hours": round(debt_h, 1)}
    if debt_h >= DEBT_WARN_H:
        extra = min(60, round(debt_h * 60 / 7 / 5) * 5 + 15)
        return Insight(
            "sleep_debt",
            "warn",
            f"Sleep debt: {debt_h:.1f} h this week",
            f"You averaged {avg_h:.1f} h against a {target_h:g} h target. Go to bed about {extra} min earlier for the next week.",
            numbers,
        )
    return Insight("sleep_debt", "good", "Sleep duration on target", f"7-night average {avg_h:.1f} h (target {target_h:g} h).", numbers)


def consistency(sleeps: list[Sleep], target_h: float, today: date) -> Insight | None:
    recent = [s for s in sleeps if s.start_time and s.end_time and today - timedelta(days=14) < s.day <= today]
    if len(recent) < 5:
        return None
    bed = [_clock_minutes(_local(s.start_time, s.tz_offset_s)) for s in recent]
    wake = [_clock_minutes(_local(s.end_time, s.tz_offset_s), pivot_hour=0) for s in recent]
    bed_sd = statistics.pstdev(bed)
    wake_median = statistics.median(wake)
    # 15 min to fall asleep, plus target asleep time, before the usual wake time.
    ideal_bed = wake_median - target_h * 60 - 15
    window = f"{_fmt_clock(ideal_bed - 15)}–{_fmt_clock(ideal_bed + 15)}"
    numbers = {
        "nights": len(recent),
        "bedtime_sd_min": round(bed_sd),
        "median_bedtime": _fmt_clock(statistics.median(bed)),
        "median_wake": _fmt_clock(wake_median),
        "suggested_bedtime": window,
    }
    if bed_sd > INCONSISTENT_BEDTIME_MIN:
        return Insight(
            "consistency",
            "warn",
            "Irregular bedtime",
            f"Your bedtime varies by ±{bed_sd:.0f} min. Keep a fixed window: lights out {window} for your usual {_fmt_clock(wake_median)} wake-up.",
            numbers,
        )
    return Insight("consistency", "info", f"Suggested bedtime {window}", f"Based on your median wake time {_fmt_clock(wake_median)} and a {target_h:g} h target.", numbers)


def stages(sleeps: list[Sleep], today: date) -> list[Insight]:
    recent = [s for s in sleeps if s.duration_s and s.deep_s is not None and s.rem_s is not None and today - timedelta(days=14) < s.day <= today]
    if len(recent) < 5:
        return []
    deep = _mean(s.deep_s / s.duration_s for s in recent)
    rem = _mean(s.rem_s / s.duration_s for s in recent)
    out = []
    if deep < DEEP_MIN_SHARE:
        out.append(
            Insight(
                "deep_sleep",
                "warn",
                f"Low deep sleep ({deep:.0%})",
                "Deep sleep is below the usual 13–23%. Avoid alcohol and heavy meals within 3 h of bed, and keep the bedroom cool (about 18 °C).",
                {"deep_share": round(deep, 3), "nights": len(recent)},
            )
        )
    if rem < REM_MIN_SHARE:
        out.append(
            Insight(
                "rem_sleep",
                "warn",
                f"Low REM sleep ({rem:.0%})",
                "REM is below the usual 20–25%. REM is concentrated late in the night, so short or cut-off sleep reduces it first. Protect your wake time and avoid late caffeine.",
                {"rem_share": round(rem, 3), "nights": len(recent)},
            )
        )
    return out


def recovery(hrv: list[Hrv], daily: list[DailySummary], today: date) -> list[Insight]:
    out = []

    def split(rows, attr):
        recent = [getattr(r, attr) for r in rows if today - timedelta(days=3) < r.day <= today]
        base = [getattr(r, attr) for r in rows if today - timedelta(days=33) < r.day <= today - timedelta(days=3)]
        return _mean(recent), _mean(base), len([b for b in base if b is not None])

    hrv_recent, hrv_base, n_hrv = split(hrv, "last_night_avg")
    if hrv_recent and hrv_base and n_hrv >= 10 and hrv_recent < hrv_base * 0.9:
        out.append(
            Insight(
                "hrv_drop",
                "warn",
                "HRV below your baseline",
                f"3-night HRV {hrv_recent:.0f} ms vs 30-day baseline {hrv_base:.0f} ms. Prioritise sleep and keep training easy until it recovers.",
                {"hrv_recent": round(hrv_recent, 1), "hrv_baseline": round(hrv_base, 1)},
            )
        )
    rhr_recent, rhr_base, n_rhr = split(daily, "resting_hr")
    if rhr_recent and rhr_base and n_rhr >= 10 and rhr_recent > rhr_base + 5:
        out.append(
            Insight(
                "rhr_rise",
                "warn",
                "Resting heart rate elevated",
                f"3-day resting HR {rhr_recent:.0f} bpm vs baseline {rhr_base:.0f} bpm. This often follows short sleep, illness, alcohol or heavy training.",
                {"rhr_recent": round(rhr_recent, 1), "rhr_baseline": round(rhr_base, 1)},
            )
        )
    return out


def late_workouts(sleeps: list[Sleep], activities: list[Activity], max_hr: float) -> Insight | None:
    hard_ends = [
        a.start_time + timedelta(seconds=a.duration_s or 0)
        for a in activities
        if a.avg_hr and a.avg_hr >= 0.75 * max_hr
    ]
    late, other = [], []
    for s in sleeps:
        if s.score is None or s.start_time is None:
            continue
        is_late = any(timedelta(0) <= s.start_time - end <= LATE_WORKOUT_WINDOW for end in hard_ends)
        (late if is_late else other).append(s.score)
    if len(late) < 3 or len(other) < 5:
        return None
    diff = statistics.fmean(other) - statistics.fmean(late)
    numbers = {"late_nights": len(late), "late_avg_score": round(statistics.fmean(late)), "other_avg_score": round(statistics.fmean(other))}
    if diff >= 5:
        return Insight(
            "late_workouts",
            "warn",
            "Hard evening workouts cost you sleep",
            f"Nights within 3 h of a hard workout score {diff:.0f} points lower. Finish intense sessions earlier, or keep evening sessions easy.",
            numbers,
        )
    return None


def build(sleeps, daily, hrv, activities, settings: dict, today: date | None = None) -> list[dict]:
    today = today or (max((s.day for s in sleeps), default=date.today()))
    target_h = settings["sleep_target_h"]
    items: list[Insight | None] = [
        sleep_debt(sleeps, target_h, today),
        consistency(sleeps, target_h, today),
        *stages(sleeps, today),
        *recovery(hrv, daily, today),
        late_workouts(sleeps, activities, settings["max_hr"]),
    ]
    order = {"warn": 0, "info": 1, "good": 2}
    return [asdict(i) for i in sorted((i for i in items if i), key=lambda i: order[i.level])]
