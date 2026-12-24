"""Database models.

Times are stored as naive UTC datetimes plus a `tz_offset_s` column (seconds
east of UTC at the time of recording), so local-time views such as bedtime or
hour-of-day views can be computed without guessing the user's time zone.
"""

from datetime import date, datetime

from sqlalchemy import JSON, BigInteger, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class GarminAccount(Base):
    __tablename__ = "garmin_account"
    id: Mapped[int] = mapped_column(primary_key=True)
    garmin_user_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    access_token_enc: Mapped[str | None] = mapped_column(Text)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    permissions: Mapped[list | None] = mapped_column(JSON)
    connected: Mapped[bool] = mapped_column(default=False)
    # PKCE state for an in-progress connect flow.
    oauth_state: Mapped[str | None] = mapped_column(String(128))
    oauth_verifier: Mapped[str | None] = mapped_column(String(256))
    # Encrypted Garmin Connect Personal API key, see app/garmin/personal.py.
    personal_token_enc: Mapped[str | None] = mapped_column(Text)
    personal_last_sync: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class RawPayload(Base):
    """Every webhook body is stored before normalising, so it can be replayed."""

    __tablename__ = "raw_payload"
    id: Mapped[int] = mapped_column(primary_key=True)
    summary_type: Mapped[str] = mapped_column(String(64), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    body: Mapped[dict] = mapped_column(JSON)
    processed: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None] = mapped_column(Text)


class Activity(Base):
    __tablename__ = "activity"
    id: Mapped[int] = mapped_column(primary_key=True)
    # Unique: the same workout arriving from the API and from a FIT file merges.
    start_time: Mapped[datetime] = mapped_column(DateTime, unique=True, index=True)
    tz_offset_s: Mapped[int] = mapped_column(Integer, default=0)
    garmin_activity_id: Mapped[int | None] = mapped_column(BigInteger)
    name: Mapped[str | None] = mapped_column(String(256))
    activity_type: Mapped[str] = mapped_column(String(64), default="other", index=True)
    duration_s: Mapped[float | None] = mapped_column(Float)
    distance_m: Mapped[float | None] = mapped_column(Float)
    elevation_gain_m: Mapped[float | None] = mapped_column(Float)
    avg_hr: Mapped[float | None] = mapped_column(Float)
    max_hr: Mapped[float | None] = mapped_column(Float)
    avg_speed_mps: Mapped[float | None] = mapped_column(Float)
    calories: Mapped[float | None] = mapped_column(Float)
    training_effect: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(16), default="api")
    samples: Mapped[list["ActivitySample"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan", order_by="ActivitySample.ts"
    )
    reviews: Mapped[list["ActivityReview"]] = relationship(cascade="all, delete-orphan", order_by="ActivityReview.id.desc()")


class ActivityReview(Base):
    """A written review of an activity (pasted from claude.ai or saved by Claude via the connector)."""

    __tablename__ = "activity_review"
    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16), default="pasted")  # pasted | claude | ollama | workers_ai
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class HealthReview(Base):
    """A saved review of a period of health data: the Health page ("health") or the Sleep page ("sleep")."""

    __tablename__ = "health_review"
    __table_args__ = (Index("ix_health_review_kind_created_at", "kind", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # health | sleep
    days: Mapped[int] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(128))
    source: Mapped[str] = mapped_column(String(16), default="workers_ai")
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AiMemory(Base):
    """What the AI knows about the user between reviews of one kind (health | sleep).

    `notes` are written by the user and never changed by the model.
    `memory` is rewritten by the model after each review, and the user can edit or clear it.
    """

    __tablename__ = "ai_memory"
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    memory: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class ActivitySample(Base):
    __tablename__ = "activity_sample"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    hr: Mapped[float | None] = mapped_column(Float)
    speed_mps: Mapped[float | None] = mapped_column(Float)
    cadence: Mapped[float | None] = mapped_column(Float)
    altitude_m: Mapped[float | None] = mapped_column(Float)
    activity: Mapped[Activity] = relationship(back_populates="samples")

    __table_args__ = (Index("ix_activity_sample_latlon", "lat", "lon"),)


class DailySummary(Base):
    __tablename__ = "daily_summary"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    steps: Mapped[int | None] = mapped_column(Integer)
    resting_hr: Mapped[float | None] = mapped_column(Float)
    calories: Mapped[float | None] = mapped_column(Float)
    active_calories: Mapped[float | None] = mapped_column(Float)
    distance_m: Mapped[float | None] = mapped_column(Float)
    stress_avg: Mapped[float | None] = mapped_column(Float)
    body_battery_high: Mapped[float | None] = mapped_column(Float)
    body_battery_low: Mapped[float | None] = mapped_column(Float)
    intensity_minutes: Mapped[float | None] = mapped_column(Float)


class HrHourly(Base):
    """All-day heart rate aggregated per local hour (sum/count, so merges are exact)."""

    __tablename__ = "hr_hourly"
    hour_local: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    hr_sum: Mapped[float] = mapped_column(Float, default=0)
    hr_count: Mapped[int] = mapped_column(Integer, default=0)
    hr_max: Mapped[float | None] = mapped_column(Float)


class Sleep(Base):
    __tablename__ = "sleep"
    day: Mapped[date] = mapped_column(Date, primary_key=True)  # wake-up date
    start_time: Mapped[datetime | None] = mapped_column(DateTime)  # UTC
    end_time: Mapped[datetime | None] = mapped_column(DateTime)  # UTC
    tz_offset_s: Mapped[int] = mapped_column(Integer, default=0)
    duration_s: Mapped[float | None] = mapped_column(Float)
    deep_s: Mapped[float | None] = mapped_column(Float)
    light_s: Mapped[float | None] = mapped_column(Float)
    rem_s: Mapped[float | None] = mapped_column(Float)
    awake_s: Mapped[float | None] = mapped_column(Float)
    score: Mapped[float | None] = mapped_column(Float)
    avg_spo2: Mapped[float | None] = mapped_column(Float)
    avg_respiration: Mapped[float | None] = mapped_column(Float)


class Hrv(Base):
    __tablename__ = "hrv"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    last_night_avg: Mapped[float | None] = mapped_column(Float)
    last_night_5min_high: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str | None] = mapped_column(String(32))


class BodyComp(Base):
    __tablename__ = "body_comp"
    measured_at: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    bmi: Mapped[float | None] = mapped_column(Float)
    body_fat_pct: Mapped[float | None] = mapped_column(Float)
    muscle_mass_kg: Mapped[float | None] = mapped_column(Float)


class UserMetrics(Base):
    __tablename__ = "user_metrics"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    vo2max: Mapped[float | None] = mapped_column(Float)
    fitness_age: Mapped[float | None] = mapped_column(Float)


class JournalEntry(Base):
    """What the user noted about a day. An entry without tags means "nothing notable", unlike a day without an entry."""

    __tablename__ = "journal_entry"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Goal(Base):
    """A running goal with a deadline: cover a distance (`run_distance`), or cover it within `target_s` (`run_time`)."""

    __tablename__ = "goal"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # run_time | run_distance
    distance_m: Mapped[float] = mapped_column(Float)
    target_s: Mapped[float | None] = mapped_column(Float)
    start_day: Mapped[date] = mapped_column(Date)
    deadline: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class BestEffort(Base):
    """Cache: fastest time over a distance inside one run. Null `seconds` means the run has no such stretch."""

    __tablename__ = "best_effort"
    activity_id: Mapped[int] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"), primary_key=True)
    distance_m: Mapped[int] = mapped_column(Integer, primary_key=True)
    seconds: Mapped[float | None] = mapped_column(Float)


class Setting(Base):
    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Job(Base):
    """Import and backfill jobs, shown on the Settings page."""

    __tablename__ = "job"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))  # import | backfill
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|done|error
    detail: Mapped[str | None] = mapped_column(Text)
    progress: Mapped[float | None] = mapped_column(Float)  # 0-100 while running, when known
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
