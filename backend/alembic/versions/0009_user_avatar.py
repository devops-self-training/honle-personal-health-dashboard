"""profile picture of each user

Revision ID: 0009
Revises: 0008
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("app_user", sa.Column("avatar", sa.LargeBinary()))
    op.add_column("app_user", sa.Column("avatar_type", sa.String(32)))
    op.add_column("app_user", sa.Column("avatar_hash", sa.String(16)))


def downgrade():
    op.drop_column("app_user", "avatar_hash")
    op.drop_column("app_user", "avatar_type")
    op.drop_column("app_user", "avatar")
