"""enhancements: user roles, audit entity/status, model verification, bulk duration

Additive only. Existing rows receive safe defaults:
  * users.role                      -> 'USER'
  * audit_logs.status               -> 'SUCCESS'
  * audit_logs.entity_type          -> derived from the existing activity_type
  * model_versions.sklearn_version  -> copied from metadata->>'sklearn_version_saved'
  * bulk_uploads.processing_ms      -> NULL (duration was not recorded before this release)

Revision ID: b7c1e2d4a9f0
Revises: 8fbf10f0496e
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = "b7c1e2d4a9f0"
down_revision = "8fbf10f0496e"
branch_labels = None
depends_on = None

UTC_DT = sa.DateTime(timezone=True).with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade():
    op.add_column("users", sa.Column("role", sa.String(10), nullable=False, server_default="USER"))
    op.create_check_constraint("ck_users_role", "users", "role IN ('ADMIN','USER')")

    op.add_column("audit_logs", sa.Column("entity_type", sa.String(30), nullable=True))
    op.add_column("audit_logs", sa.Column("status", sa.String(10), nullable=False, server_default="SUCCESS"))
    op.create_check_constraint("ck_audit_logs_status", "audit_logs", "status IN ('SUCCESS','FAILURE')")
    op.execute("""
        UPDATE audit_logs SET entity_type = CASE
            WHEN activity_type IN ('USER_REGISTERED','LOGIN','LOGOUT','PASSWORD_CHANGED','SETTINGS_UPDATED','THRESHOLD_CHANGED') THEN 'user'
            WHEN activity_type = 'LOGIN_FAILED' THEN 'user'
            WHEN activity_type IN ('PREDICTION_CREATED','RECORD_DELETED') THEN 'prediction'
            WHEN activity_type = 'BULK_UPLOAD' THEN 'bulk_upload'
            WHEN activity_type = 'REPORT_GENERATED' THEN 'report'
            WHEN activity_type = 'EXPORT_CSV' THEN 'export'
            WHEN activity_type = 'MODEL_VERSION_REGISTERED' THEN 'model_version'
        END
    """)
    op.execute("UPDATE audit_logs SET status = 'FAILURE' WHERE activity_type = 'LOGIN_FAILED'")

    op.add_column("model_versions", sa.Column("sklearn_version", sa.String(20), nullable=True))
    op.add_column("model_versions", sa.Column("last_verified_at", UTC_DT, nullable=True))
    op.add_column("model_versions", sa.Column("last_verification_status", sa.String(20), nullable=True))
    if op.get_bind().dialect.name == "mysql":
        op.execute("UPDATE model_versions SET sklearn_version = JSON_UNQUOTE(JSON_EXTRACT(metadata, '$.sklearn_version_saved'))")
    else:
        op.execute("UPDATE model_versions SET sklearn_version = metadata->>'sklearn_version_saved'")

    op.add_column("bulk_uploads", sa.Column("processing_ms", sa.Integer(), nullable=True))


def downgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    op.drop_column("bulk_uploads", "processing_ms")
    op.drop_column("model_versions", "last_verification_status")
    op.drop_column("model_versions", "last_verified_at")
    op.drop_column("model_versions", "sklearn_version")
    if any(c["name"] == "ck_audit_logs_status" for c in insp.get_check_constraints("audit_logs")):
        op.drop_constraint("ck_audit_logs_status", "audit_logs", type_="check")
    op.drop_column("audit_logs", "status")
    op.drop_column("audit_logs", "entity_type")
    if any(c["name"] == "ck_users_role" for c in insp.get_check_constraints("users")):
        op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_column("users", "role")
