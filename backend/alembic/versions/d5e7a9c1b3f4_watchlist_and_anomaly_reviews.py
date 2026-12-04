"""NextPay: watchlist_entries and anomaly_reviews tables

Additive only: two new tables. No existing table, column or row is changed.

Revision ID: d5e7a9c1b3f4
Revises: c3d5f7a9b1e2
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import FunctionElement

revision = "d5e7a9c1b3f4"
down_revision = "c3d5f7a9b1e2"
branch_labels = None
depends_on = None


class _utcnow_sql(FunctionElement):
    type = sa.DateTime(timezone=True)
    inherit_cache = True


@compiles(_utcnow_sql, "postgresql")
def _compile_pg(element, compiler, **kw):
    return "now()"


@compiles(_utcnow_sql, "mysql")
def _compile_mysql(element, compiler, **kw):
    return "CURRENT_TIMESTAMP(6)"


UTC_DT = sa.DateTime(timezone=True).with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade():
    op.create_table(
        "watchlist_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_reference", sa.String(64), nullable=False),
        sa.Column("created_at", UTC_DT, server_default=_utcnow_sql()),
        sa.UniqueConstraint("user_id", "customer_reference", name="uq_watchlist_user_customer"),
    )
    op.create_index("ix_watchlist_entries_user_id", "watchlist_entries", ["user_id"])
    op.create_table(
        "anomaly_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("prediction_id", sa.Integer(), sa.ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("anomaly_key", sa.String(60), nullable=False),
        sa.Column("reviewed_at", UTC_DT, server_default=_utcnow_sql()),
        sa.UniqueConstraint("user_id", "prediction_id", "anomaly_key", name="uq_anomaly_review"),
    )
    op.create_index("ix_anomaly_reviews_user_id", "anomaly_reviews", ["user_id"])


def downgrade():
    op.drop_index("ix_anomaly_reviews_user_id", table_name="anomaly_reviews")
    op.drop_table("anomaly_reviews")
    op.drop_index("ix_watchlist_entries_user_id", table_name="watchlist_entries")
    op.drop_table("watchlist_entries")
