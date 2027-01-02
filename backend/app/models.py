"""Database models.

Times are stored as naive UTC datetimes plus a `tz_offset_s` column (seconds
east of UTC at the time of recording), so local-time views such as bedtime or
hour-of-day views can be computed without guessing the user's time zone.

`UserKeyed`, `UserOwned`, `ActivityChild` and `SystemOnly` say who may use a row.
Every table must use one of them, see app/db.py.
"""

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import ActivityChild, Base, SystemOnly, UserKeyed, UserOwned


class User(SystemOnly, Base):
    """Someone who may sign in. An invited user has no identity yet."""

    __tablename__ = "app_user"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # lower case
    name: Mapped[str | None] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16), default="member")  # admin | member
    active: Mapped[bool] = mapped_column(default=True)
    # Reviews send health data to Cloudflare, so each user turns them on.
    ai_reviews_enabled: Mapped[bool] = mapped_column(default=False)
    # SHA-256 of the secret in this user's claude.ai connector URL.
    mcp_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Profile picture from the identity provider, copied at each sign-in (app/avatars.py).
    # Deferred: every request loads the user, and only the picture route needs the bytes.
    avatar: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    avatar_type: Mapped[str | None] = mapped_column(String(32))
    # Part of the picture URL, so browsers can cache it until it changes.
    avatar_hash: Mapped[str | None] = mapped_column(String(16))
    # Part of every session cookie. Raising it signs the user out on every device.
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class UserIdentity(SystemOnly, Base):
    """A sign-in at the identity provider. One user can have several, such as GitHub and Google."""

    __tablename__ = "user_identity"
    issuer: Mapped[str] = mapped_column(String(256), primary_key=True)
    subject: Mapped[str] = mapped_column(String(256), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class GarminAccount(UserOwned, Base):
    """One row per user."""

    __tablename__ = "garmin_account"
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), unique=True)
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


class RawPayload(SystemOnly, Base):
    """Every webhook body is stored before normalising, so it can be replayed."""

    __tablename__ = "raw_payload"
    id: Mapped[int] = mapped_column(primary_key=True)
    # Null when no user has this Garmin account.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    summary_type: Mapped[str] = mapped_column(String(64), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    body: Mapped[dict] = mapped_column(JSON)
    processed: Mapped[bool] = mapped_column(default=False)
    error: Mapped[str | None] = mapped_column(Text)


class Activity(UserOwned, Base):
    __tablename__ = "activity"
    # Unique: the same workout arriving from the API and from a FIT file merges.
    __table_args__ = (UniqueConstraint("user_id", "start_time", name="uq_activity_user_start"),)
    # The unique constraint already serves lookups by user.
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    id: Mapped[int] = mapped_column(primary_key=True)
    start_time: Mapped[datetime] = mapped_column(DateTime)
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


class ActivityReview(ActivityChild, Base):
    """A written review of an activity (from Workers AI or saved by Claude via the connector)."""

    __tablename__ = "activity_review"
    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16), default="pasted")  # claude | workers_ai; older rows: pasted | ollama
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class HealthReview(UserOwned, Base):
    """A saved review of a period of health data: the Health page ("health") or the Sleep page ("sleep")."""

    __tablename__ = "health_review"
    __table_args__ = (Index("ix_health_review_user_kind_created_at", "user_id", "kind", "created_at"),)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # health | sleep
    days: Mapped[int] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(128))
    source: Mapped[str] = mapped_column(String(16), default="workers_ai")
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AiMemory(UserKeyed, Base):
    """What the AI knows about the user between reviews of one kind (health | sleep).

    `notes` are written by the user and never changed by the model.
    `memory` is rewritten by the model after each review, and the user can edit or clear it.
    """

    __tablename__ = "ai_memory"
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    memory: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class ActivitySample(ActivityChild, Base):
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


class DailySummary(UserKeyed, Base):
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


class HrHourly(UserKeyed, Base):
    """All-day heart rate aggregated per local hour (sum/count, so merges are exact)."""

    __tablename__ = "hr_hourly"
    hour_local: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    hr_sum: Mapped[float] = mapped_column(Float, default=0)
    hr_count: Mapped[int] = mapped_column(Integer, default=0)
    hr_max: Mapped[float | None] = mapped_column(Float)


class Sleep(UserKeyed, Base):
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
    # Stage timeline: [[start, end, stage], ...], UTC epoch seconds; stage is deep, light, rem or awake.
    stages: Mapped[list | None] = mapped_column(JSON)


class Hrv(UserKeyed, Base):
    __tablename__ = "hrv"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    last_night_avg: Mapped[float | None] = mapped_column(Float)
    last_night_5min_high: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str | None] = mapped_column(String(32))


class BodyComp(UserKeyed, Base):
    __tablename__ = "body_comp"
    measured_at: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    bmi: Mapped[float | None] = mapped_column(Float)
    body_fat_pct: Mapped[float | None] = mapped_column(Float)
    muscle_mass_kg: Mapped[float | None] = mapped_column(Float)


class UserMetrics(UserKeyed, Base):
    __tablename__ = "user_metrics"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    vo2max: Mapped[float | None] = mapped_column(Float)
    fitness_age: Mapped[float | None] = mapped_column(Float)


class JournalEntry(UserKeyed, Base):
    """What the user noted about a day. An entry without tags means "nothing notable", unlike a day without an entry."""

    __tablename__ = "journal_entry"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Goal(UserOwned, Base):
    """A running goal with a deadline: cover a distance (`run_distance`), or cover it within `target_s` (`run_time`)."""

    __tablename__ = "goal"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))  # run_time | run_distance
    distance_m: Mapped[float] = mapped_column(Float)
    target_s: Mapped[float | None] = mapped_column(Float)
    start_day: Mapped[date] = mapped_column(Date)
    deadline: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class BestEffort(ActivityChild, Base):
    """Cache: fastest time over a distance inside one run. Null `seconds` means the run has no such stretch."""

    __tablename__ = "best_effort"
    activity_id: Mapped[int] = mapped_column(ForeignKey("activity.id", ondelete="CASCADE"), primary_key=True)
    distance_m: Mapped[int] = mapped_column(Integer, primary_key=True)
    seconds: Mapped[float | None] = mapped_column(Float)


class Setting(UserKeyed, Base):
    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Job(UserOwned, Base):
    """Import and backfill jobs, shown on the Settings page."""

    __tablename__ = "job"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))  # import | backfill
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|done|error
    detail: Mapped[str | None] = mapped_column(Text)
    progress: Mapped[float | None] = mapped_column(Float)  # 0-100 while running, when known
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
