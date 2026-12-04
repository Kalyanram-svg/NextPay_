"""v1.2: prediction_outcomes table (actual outcome tracking)

Additive only: one new table linked 1:1 to predictions. No existing table or row is changed.
A prediction without a row here is treated as PENDING.

Revision ID: c3d5f7a9b1e2
Revises: b7c1e2d4a9f0
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import FunctionElement

revision = "c3d5f7a9b1e2"
down_revision = "b7c1e2d4a9f0"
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
        "prediction_outcomes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("prediction_id", sa.Integer(), sa.ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("outcome", sa.String(10), nullable=False, server_default="PENDING"),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column("updated_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", UTC_DT, server_default=_utcnow_sql()),
        sa.Column("updated_at", UTC_DT, server_default=_utcnow_sql()),
        sa.CheckConstraint("outcome IN ('PENDING','DEFAULTED','PAID')", name="ck_prediction_outcomes_outcome"),
        sa.UniqueConstraint("prediction_id", name="uq_prediction_outcomes_prediction_id"),
    )
    op.create_index("ix_prediction_outcomes_prediction_id", "prediction_outcomes", ["prediction_id"])


def downgrade():
    op.drop_index("ix_prediction_outcomes_prediction_id", table_name="prediction_outcomes")
    op.drop_table("prediction_outcomes")
