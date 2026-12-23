"""ai memory profile

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_memory",
        sa.Column("kind", sa.String(16), primary_key=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("memory", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("ai_memory")
