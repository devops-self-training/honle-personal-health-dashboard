"""personal garmin token

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("garmin_account", sa.Column("personal_token_enc", sa.Text(), nullable=True))
    op.add_column("garmin_account", sa.Column("personal_last_sync", sa.Date(), nullable=True))


def downgrade():
    op.drop_column("garmin_account", "personal_last_sync")
    op.drop_column("garmin_account", "personal_token_enc")
