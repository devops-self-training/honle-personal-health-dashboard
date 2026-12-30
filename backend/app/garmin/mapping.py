"""Map Garmin Health/Activity API push payload items into the database.

Field names follow the Garmin Connect Developer Program "Health API" and
"Activity API" specs. Each handler takes one summary item (a dict) and is
defensive: unknown or missing fields are skipped, never fatal.
"""

import logging
from collections.abc import Callable
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.ingest import normalize as n

log = logging.getLogger(__name__)


def _day(item: dict) -> date | None:
    value = item.get("calendarDate")
    return date.fromisoformat(value) if value else None


def _offset(item: dict) -> int:
    return int(item.get("startTimeOffsetInSeconds") or 0)


def _kg(grams):
    return grams / 1000 if grams is not None else None


def handle_dailies(db: Session, item: dict) -> None:
    day = _day(item)
    if not day:
        return
    moderate = item.get("moderateIntensityDurationInSeconds")
    vigorous = item.get("vigorousIntensityDurationInSeconds")
    intensity = None
    if moderate is not None or vigorous is not None:
        # Garmin counts vigorous minutes double.
        intensity = ((moderate or 0) + 2 * (vigorous or 0)) / 60
    active = item.get("activeKilocalories")
    bmr = item.get("bmrKilocalories")
    n.upsert_daily(
        db,
        day,
        steps=item.get("steps"),
        resting_hr=item.get("restingHeartRateInBeatsPerMinute"),
        active_calories=active,
        calories=(active or 0) + (bmr or 0) if active is not None or bmr is not None else None,
        distance_m=item.get("distanceInMeters"),
        stress_avg=item.get("averageStressLevel") if (item.get("averageStressLevel") or -1) >= 0 else None,
        intensity_minutes=intensity,
    )
    start = item.get("startTimeInSeconds")
    hr_samples = item.get("timeOffsetHeartRateSamples") or {}
    if start is not None and hr_samples:
        base_local = n.utc_from_epoch(start + _offset(item))
        n.set_hr_hourly(db, ((base_local + timedelta(seconds=int(k)), v) for k, v in hr_samples.items()))


def handle_stress_details(db: Session, item: dict) -> None:
    day = _day(item)
    values = [v for v in (item.get("timeOffsetBodyBatteryValues") or {}).values() if v is not None and v >= 0]
    if day and values:
        n.upsert_daily(db, day, body_battery_high=max(values), body_battery_low=min(values))


def handle_sleeps(db: Session, item: dict) -> None:
    day = _day(item)
    if not day:
        return
    start = item.get("startTimeInSeconds")
    duration = item.get("durationInSeconds")
    score = item.get("overallSleepScore")
    spo2 = item.get("timeOffsetSleepSpo2") or {}
    resp = item.get("timeOffsetSleepRespiration") or {}
    levels = item.get("sleepLevelsMap") or {}
    stages = n.sleep_stages(
        (span.get("startTimeInSeconds"), span.get("endTimeInSeconds"), stage)
        for stage, spans in levels.items()
        for span in spans or []
        if isinstance(span, dict)
    )
    n.upsert_sleep(
        db,
        day,
        start_time=n.utc_from_epoch(start),
        end_time=n.utc_from_epoch(start + duration) if start is not None and duration is not None else None,
        tz_offset_s=_offset(item),
        duration_s=duration,
        deep_s=item.get("deepSleepDurationInSeconds"),
        light_s=item.get("lightSleepDurationInSeconds"),
        rem_s=item.get("remSleepInSeconds"),
        awake_s=item.get("awakeDurationInSeconds"),
        score=score.get("value") if isinstance(score, dict) else score,
        avg_spo2=sum(spo2.values()) / len(spo2) if spo2 else None,
        avg_respiration=sum(resp.values()) / len(resp) if resp else None,
        stages=stages,
    )


def handle_hrv(db: Session, item: dict) -> None:
    day = _day(item)
    if day:
        n.upsert_hrv(db, day, last_night_avg=item.get("lastNightAvg"), last_night_5min_high=item.get("lastNight5MinHigh"))


def handle_body_comps(db: Session, item: dict) -> None:
    ts = n.utc_from_epoch(item.get("measurementTimeInSeconds"))
    if ts:
        n.upsert_body_comp(
            db,
            ts,
            weight_kg=_kg(item.get("weightInGrams")),
            bmi=item.get("bodyMassIndex"),
            body_fat_pct=item.get("bodyFatInPercent"),
            muscle_mass_kg=_kg(item.get("muscleMassInGrams")),
        )


def handle_user_metrics(db: Session, item: dict) -> None:
    day = _day(item)
    if day:
        n.upsert_user_metrics(db, day, vo2max=item.get("vo2Max"), fitness_age=item.get("fitnessAge"))


def _activity_values(s: dict) -> dict:
    return dict(
        garmin_activity_id=s.get("activityId"),
        name=s.get("activityName"),
        activity_type=(s.get("activityType") or "other").lower(),
        tz_offset_s=_offset(s),
        duration_s=s.get("durationInSeconds"),
        distance_m=s.get("distanceInMeters"),
        elevation_gain_m=s.get("totalElevationGainInMeters"),
        avg_hr=s.get("averageHeartRateInBeatsPerMinute"),
        max_hr=s.get("maxHeartRateInBeatsPerMinute"),
        avg_speed_mps=s.get("averageSpeedInMetersPerSecond"),
        calories=s.get("activeKilocalories"),
        source="api",
    )


def handle_activities(db: Session, item: dict) -> None:
    start = n.utc_from_epoch(item.get("startTimeInSeconds"))
    if start:
        n.upsert_activity(db, start, **_activity_values(item))


def handle_activity_details(db: Session, item: dict) -> None:
    summary = dict(item.get("summary") or {})
    summary.setdefault("activityId", item.get("activityId"))
    start = n.utc_from_epoch(summary.get("startTimeInSeconds"))
    if not start:
        return
    samples = [
        dict(
            ts=n.utc_from_epoch(s["startTimeInSeconds"]),
            lat=s.get("latitudeInDegree"),
            lon=s.get("longitudeInDegree"),
            hr=s.get("heartRate"),
            speed_mps=s.get("speedMetersPerSecond"),
            cadence=s.get("stepsPerMinute") or s.get("bikeCadenceInRPM"),
            altitude_m=s.get("elevationInMeters"),
        )
        for s in item.get("samples") or []
        if s.get("startTimeInSeconds") is not None
    ]
    n.upsert_activity(db, start, samples=samples, **_activity_values(summary))


HANDLERS: dict[str, Callable[[Session, dict], None]] = {
    "dailies": handle_dailies,
    "stressDetails": handle_stress_details,
    "sleeps": handle_sleeps,
    "hrv": handle_hrv,
    "bodyComps": handle_body_comps,
    "userMetrics": handle_user_metrics,
    "activities": handle_activities,
    "manuallyUpdatedActivities": handle_activities,
    "activityDetails": handle_activity_details,
}

# Summary types we accept but do not store yet (so Garmin still gets a 200).
IGNORED = {"epochs", "pulseox", "respiration", "healthSnapshot", "bloodPressures", "skinTemp", "moveiq", "activityFiles"}
