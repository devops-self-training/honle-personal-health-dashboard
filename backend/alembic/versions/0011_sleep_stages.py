"""sleep stage timeline, for the night detail

Revision ID: 0011
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sleep", sa.Column("stages", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("sleep", "stages")
