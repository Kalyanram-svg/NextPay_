"""NextPay: customer_data_disputes table

Additive only: adds the customer_data_disputes table for the Customer Credit Data
Dispute Officer stakeholder and Credit Data Dispute & Correction Tracker feature.
No existing table, column or row is changed or deleted.

Revision ID: e6f8a0b2c4d6
Revises: d5e7a9c1b3f4
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import FunctionElement

revision = "e6f8a0b2c4d6"
down_revision = "d5e7a9c1b3f4"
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
        "customer_data_disputes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("prediction_id", sa.Integer(), sa.ForeignKey("predictions.id", ondelete="CASCADE"), nullable=True),
        sa.Column("customer_reference", sa.String(64), nullable=False),
        sa.Column("disputed_field", sa.String(30), nullable=False),
        sa.Column("original_value", sa.Double(), nullable=False),
        sa.Column("reported_value", sa.Double(), nullable=False),
        sa.Column("dispute_category", sa.String(60), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), server_default="Received", nullable=False),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("verified_value", sa.Double(), nullable=True),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_at", UTC_DT, nullable=True),
        sa.Column("created_at", UTC_DT, server_default=_utcnow_sql(), nullable=False),
        sa.Column("updated_at", UTC_DT, server_default=_utcnow_sql(), nullable=False),
        sa.CheckConstraint(
            "status IN ('Received', 'Under Review', 'Resolved', 'Rejected')",
            name="ck_customer_data_disputes_status"
        ),
        sa.CheckConstraint(
            "dispute_category IN ('Incorrect Bill Amount', 'Incorrect Payment Amount', 'Incorrect Repayment Status', 'Incorrect Credit Limit', 'Other Financial Data Discrepancy')",
            name="ck_customer_data_disputes_category"
        ),
    )
    op.create_index("ix_customer_data_disputes_user_id", "customer_data_disputes", ["user_id"])
    op.create_index("ix_customer_data_disputes_pred_id", "customer_data_disputes", ["prediction_id"])
    op.create_index("ix_customer_data_disputes_cust_ref", "customer_data_disputes", ["customer_reference"])
    op.create_index("ix_customer_data_disputes_status", "customer_data_disputes", ["status"])


def downgrade():
    op.drop_index("ix_customer_data_disputes_status", table_name="customer_data_disputes")
    op.drop_index("ix_customer_data_disputes_cust_ref", table_name="customer_data_disputes")
    op.drop_index("ix_customer_data_disputes_pred_id", table_name="customer_data_disputes")
    op.drop_index("ix_customer_data_disputes_user_id", table_name="customer_data_disputes")
    op.drop_table("customer_data_disputes")
