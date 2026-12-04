"""Add visitor activity and database rate-limit storage.

Revision ID: f7a9b1c3d5e7
Revises: e6f8a0b2c4d6
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "f7a9b1c3d5e7"
down_revision = "e6f8a0b2c4d6"
branch_labels = None
depends_on = None

UTC_DT = sa.DateTime(timezone=True).with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade():
    op.add_column(
        "users",
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("users", sa.Column("last_activity_at", UTC_DT, nullable=True))
    op.create_index("ix_users_is_demo_last_activity_at", "users", ["is_demo", "last_activity_at"])
    op.create_table(
        "rate_limits",
        sa.Column("bucket_key", sa.String(length=128), nullable=False),
        sa.Column("window_start", UTC_DT, nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.Column("expires_at", UTC_DT, nullable=False),
        sa.PrimaryKeyConstraint("bucket_key", "window_start"),
    )
    op.create_index("ix_rate_limits_expires_at", "rate_limits", ["expires_at"])


def downgrade():
    op.drop_index("ix_rate_limits_expires_at", table_name="rate_limits")
    op.drop_table("rate_limits")
    op.drop_index("ix_users_is_demo_last_activity_at", table_name="users")
    op.drop_column("users", "last_activity_at")
    op.drop_column("users", "is_demo")
