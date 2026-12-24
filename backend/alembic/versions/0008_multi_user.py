"""users, and an owner for every row

Existing data goes to the user in OWNER_EMAIL, who becomes the first admin.

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

from app.config import get_settings

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

# Table -> key within one user. The primary key becomes (user_id, key).
KEYED = {
    "daily_summary": "day",
    "hr_hourly": "hour_local",
    "sleep": "day",
    "hrv": "day",
    "body_comp": "measured_at",
    "user_metrics": "day",
    "setting": "key",
    "ai_memory": "kind",
    "journal_entry": "day",
}
OWNED = ("activity", "health_review", "job", "goal", "garmin_account")
INDEXED = ("job", "goal", "raw_payload")


def _create_owner(conn) -> int | None:
    """The user who gets the existing rows, or None on an empty install."""
    tables = (*KEYED, *OWNED, "raw_payload")
    if not any(conn.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {t})")) for t in tables):
        return None
    email = get_settings().owner_email.strip().lower()
    if not email:
        raise RuntimeError("This database has data from one user. Set OWNER_EMAIL in .env to the email of that user, then start again.")
    return conn.scalar(
        sa.text("INSERT INTO app_user (email, role, active, ai_reviews_enabled) VALUES (:email, 'admin', true, true) RETURNING id"), {"email": email}
    )


def _one_garmin_account(conn) -> None:
    """Old versions could create a second, empty account row. Each user may have only one."""
    conn.execute(
        sa.text(
            "DELETE FROM garmin_account a WHERE NOT connected AND garmin_user_id IS NULL AND personal_token_enc IS NULL"
            " AND access_token_enc IS NULL AND refresh_token_enc IS NULL AND personal_last_sync IS NULL"
            " AND EXISTS (SELECT 1 FROM garmin_account b WHERE b.id < a.id)"
        )
    )
    if conn.scalar(sa.text("SELECT count(*) FROM garmin_account")) > 1:
        raise RuntimeError("garmin_account has more than one row with data. Delete the rows you do not use, then start again.")


def _add_user_id(table: str, owner: int | None, nullable: bool = False) -> None:
    op.add_column(table, sa.Column("user_id", sa.Integer()))
    if owner is not None:
        op.execute(sa.text(f"UPDATE {table} SET user_id = :owner").bindparams(owner=owner))
    if not nullable:
        op.alter_column(table, "user_id", nullable=False)
    op.create_foreign_key(f"{table}_user_id_fkey", table, "app_user", ["user_id"], ["id"], ondelete="CASCADE")


def upgrade():
    op.create_table(
        "app_user",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("name", sa.String(256)),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("ai_reviews_enabled", sa.Boolean(), nullable=False),
        sa.Column("mcp_token_hash", sa.String(64), unique=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("last_login_at", sa.DateTime()),
    )
    op.create_table(
        "user_identity",
        sa.Column("issuer", sa.String(256), primary_key=True),
        sa.Column("subject", sa.String(256), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_user_identity_user_id", "user_identity", ["user_id"])

    conn = op.get_bind()
    _one_garmin_account(conn)
    owner = _create_owner(conn)

    for table, key in KEYED.items():
        _add_user_id(table, owner)
        op.drop_constraint(f"{table}_pkey", table, type_="primary")
        op.create_primary_key(f"{table}_pkey", table, ["user_id", key])
    for table in OWNED:
        _add_user_id(table, owner)
    _add_user_id("raw_payload", owner, nullable=True)
    for table in INDEXED:
        op.create_index(f"ix_{table}_user_id", table, ["user_id"])

    op.create_unique_constraint("garmin_account_user_id_key", "garmin_account", ["user_id"])
    op.drop_index("ix_activity_start_time", "activity")
    op.create_unique_constraint("uq_activity_user_start", "activity", ["user_id", "start_time"])
    op.drop_index("ix_health_review_kind_created_at", "health_review")
    op.create_index("ix_health_review_user_kind_created_at", "health_review", ["user_id", "kind", "created_at"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM app_user")) > 1:
        raise RuntimeError("There is more than one user, and the old schema cannot keep their data apart. Restore a backup instead.")
    op.drop_index("ix_health_review_user_kind_created_at", "health_review")
    op.create_index("ix_health_review_kind_created_at", "health_review", ["kind", "created_at"])
    op.drop_constraint("uq_activity_user_start", "activity", type_="unique")
    op.create_index("ix_activity_start_time", "activity", ["start_time"], unique=True)
    # Dropping the column also drops its indexes and constraints, including the primary keys.
    for table in (*OWNED, "raw_payload"):
        op.drop_column(table, "user_id")
    for table, key in KEYED.items():
        op.drop_column(table, "user_id")
        op.create_primary_key(f"{table}_pkey", table, [key])
    op.drop_table("user_identity")
    op.drop_table("app_user")
