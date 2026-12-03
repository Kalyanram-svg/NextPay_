"""NextPay: consolidate visitor/demo records into the shared public workspace

Safe, lossless, and genuinely reversible migration:
  * Creates the canonical non-login workspace user ('public-workspace@nextpay.local') if absent.
  * Preserves all existing columns, foreign-key constraints, user accounts, and audit_logs.
  * Records original user-to-record ownership mappings in `public_workspace_ownership_backup`
    so `downgrade()` restores exact original `user_id` / `reviewed_by` / `updated_by` values.
  * Archives overlapping duplicate `watchlist_entries` and `anomaly_reviews` rows (including
    their original id, user_id, and timestamps) in `public_workspace_watchlist_archive` and
    `public_workspace_anomaly_archive` before consolidating active rows, and restores them
    losslessly on `downgrade()`.

Revision ID: f1a2b3c4d5e6
Revises: f7a9b1c3d5e7
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "f1a2b3c4d5e6"
down_revision = "f7a9b1c3d5e7"
branch_labels = None
depends_on = None

WORKSPACE_EMAIL = "public-workspace@nextpay.local"
LEGACY_DEMO_EMAIL = "nextpay-demo@local.invalid"
NON_LOGIN_HASH = "!public-workspace-no-login!"

OWNERSHIP_TARGETS = (
    ("bulk_uploads", "user_id"),
    ("predictions", "user_id"),
    ("watchlist_entries", "user_id"),
    ("anomaly_reviews", "user_id"),
    ("customer_data_disputes", "user_id"),
    ("customer_data_disputes", "reviewed_by"),
    ("prediction_outcomes", "updated_by"),
)


def _create_backup_and_archive_tables():
    op.create_table(
        "public_workspace_ownership_backup",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("table_name", sa.String(64), nullable=False),
        sa.Column("record_id", sa.Integer(), nullable=False),
        sa.Column("column_name", sa.String(32), nullable=False),
        sa.Column("original_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("migrated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("table_name", "record_id", "column_name", name="uq_pw_ownership_backup"),
    )
    op.create_index(
        "ix_pw_ownership_backup_table_col",
        "public_workspace_ownership_backup",
        ["table_name", "column_name"],
    )

    op.create_table(
        "public_workspace_watchlist_archive",
        sa.Column("original_id", sa.Integer(), primary_key=True),
        sa.Column("original_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("customer_reference", sa.String(64), nullable=False),
        sa.Column("original_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("merged_into_id", sa.Integer(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "public_workspace_anomaly_archive",
        sa.Column("original_id", sa.Integer(), primary_key=True),
        sa.Column("original_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("prediction_id", sa.Integer(), sa.ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("anomaly_key", sa.String(60), nullable=False),
        sa.Column("original_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("merged_into_id", sa.Integer(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def upgrade():
    conn = op.get_bind()

    _create_backup_and_archive_tables()

    ws_id = conn.execute(
        sa.text("SELECT id FROM users WHERE email = :email"),
        {"email": WORKSPACE_EMAIL},
    ).scalar()

    if ws_id is None:
        legacy_settings = conn.execute(
            sa.text("SELECT settings FROM users WHERE email = :email"),
            {"email": LEGACY_DEMO_EMAIL},
        ).scalar()
        settings_json = json.dumps(legacy_settings or {})
        ws_id = conn.execute(
            sa.text(
                """
                INSERT INTO users (email, full_name, password_hash, is_active, role, is_demo, settings)
                VALUES (:email, :full_name, :password_hash, true, 'USER', false, CAST(:settings AS jsonb))
                RETURNING id
                """
            ),
            {
                "email": WORKSPACE_EMAIL,
                "full_name": "NextPay Public Workspace",
                "password_hash": NON_LOGIN_HASH,
                "settings": settings_json,
            },
        ).scalar()

    non_admin_user_ids = "SELECT id FROM users WHERE role = 'USER' AND id <> :ws_id"

    # 1. Losslessly archive overlapping watchlist_entries before consolidating active rows.
    conn.execute(
        sa.text(
            f"""
            WITH candidates AS (
                SELECT id, user_id, customer_reference, created_at,
                       CASE WHEN user_id = :ws_id THEN 0 ELSE 1 END AS prio
                FROM watchlist_entries
                WHERE user_id = :ws_id OR user_id IN ({non_admin_user_ids})
            ),
            ranked AS (
                SELECT id, user_id, customer_reference, created_at,
                       FIRST_VALUE(id) OVER (
                           PARTITION BY customer_reference
                           ORDER BY prio ASC, id ASC
                       ) AS survivor_id
                FROM candidates
            )
            INSERT INTO public_workspace_watchlist_archive
                (original_id, original_user_id, customer_reference, original_created_at, merged_into_id)
            SELECT id, user_id, customer_reference, created_at, survivor_id
            FROM ranked
            WHERE id <> survivor_id
            ON CONFLICT (original_id) DO NOTHING
            """
        ),
        {"ws_id": ws_id},
    )
    conn.execute(
        sa.text(
            """
            DELETE FROM watchlist_entries
            WHERE id IN (SELECT original_id FROM public_workspace_watchlist_archive)
            """
        )
    )

    # 2. Losslessly archive overlapping anomaly_reviews before consolidating active rows.
    conn.execute(
        sa.text(
            f"""
            WITH candidates AS (
                SELECT id, user_id, prediction_id, anomaly_key, reviewed_at,
                       CASE WHEN user_id = :ws_id THEN 0 ELSE 1 END AS prio
                FROM anomaly_reviews
                WHERE user_id = :ws_id OR user_id IN ({non_admin_user_ids})
            ),
            ranked AS (
                SELECT id, user_id, prediction_id, anomaly_key, reviewed_at,
                       FIRST_VALUE(id) OVER (
                           PARTITION BY prediction_id, anomaly_key
                           ORDER BY prio ASC, id ASC
                       ) AS survivor_id
                FROM candidates
            )
            INSERT INTO public_workspace_anomaly_archive
                (original_id, original_user_id, prediction_id, anomaly_key, original_reviewed_at, merged_into_id)
            SELECT id, user_id, prediction_id, anomaly_key, reviewed_at, survivor_id
            FROM ranked
            WHERE id <> survivor_id
            ON CONFLICT (original_id) DO NOTHING
            """
        ),
        {"ws_id": ws_id},
    )
    conn.execute(
        sa.text(
            """
            DELETE FROM anomaly_reviews
            WHERE id IN (SELECT original_id FROM public_workspace_anomaly_archive)
            """
        )
    )

    # 3. Record original ownership for all active rows, then reassign to the shared workspace.
    for table, col in OWNERSHIP_TARGETS:
        conn.execute(
            sa.text(
                f"""
                INSERT INTO public_workspace_ownership_backup
                    (table_name, record_id, column_name, original_user_id)
                SELECT :table_name, id, :col_name, {col}
                FROM {table}
                WHERE {col} IN ({non_admin_user_ids})
                ON CONFLICT (table_name, record_id, column_name) DO NOTHING
                """
            ),
            {"table_name": table, "col_name": col, "ws_id": ws_id},
        )
        conn.execute(
            sa.text(f"UPDATE {table} SET {col} = :ws_id WHERE {col} IN ({non_admin_user_ids})"),
            {"ws_id": ws_id},
        )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = set(inspector.get_table_names())

    # 1. Restore original ownership mappings on all surviving active records.
    if "public_workspace_ownership_backup" in existing_tables:
        for table, col in OWNERSHIP_TARGETS:
            conn.execute(
                sa.text(
                    f"""
                    UPDATE {table} AS t
                    SET {col} = b.original_user_id
                    FROM public_workspace_ownership_backup AS b
                    WHERE b.table_name = :table_name
                      AND b.column_name = :col_name
                      AND t.id = b.record_id
                    """
                ),
                {"table_name": table, "col_name": col},
            )

    # 2. Restore archived overlapping watchlist_entries with original ids, owners, and timestamps.
    if "public_workspace_watchlist_archive" in existing_tables:
        conn.execute(
            sa.text(
                """
                INSERT INTO watchlist_entries (id, user_id, customer_reference, created_at)
                SELECT original_id, original_user_id, customer_reference, original_created_at
                FROM public_workspace_watchlist_archive
                ON CONFLICT (id) DO NOTHING
                """
            )
        )
        conn.execute(
            sa.text(
                """
                SELECT setval(
                    pg_get_serial_sequence('watchlist_entries', 'id'),
                    COALESCE((SELECT MAX(id) FROM watchlist_entries), 1),
                    (SELECT COUNT(*) > 0 FROM watchlist_entries)
                )
                """
            )
        )

    # 3. Restore archived overlapping anomaly_reviews with original ids, owners, and timestamps.
    if "public_workspace_anomaly_archive" in existing_tables:
        conn.execute(
            sa.text(
                """
                INSERT INTO anomaly_reviews (id, user_id, prediction_id, anomaly_key, reviewed_at)
                SELECT original_id, original_user_id, prediction_id, anomaly_key, original_reviewed_at
                FROM public_workspace_anomaly_archive
                ON CONFLICT (id) DO NOTHING
                """
            )
        )
        conn.execute(
            sa.text(
                """
                SELECT setval(
                    pg_get_serial_sequence('anomaly_reviews', 'id'),
                    COALESCE((SELECT MAX(id) FROM anomaly_reviews), 1),
                    (SELECT COUNT(*) > 0 FROM anomaly_reviews)
                )
                """
            )
        )

    # 4. Drop migration backup/archive tables.
    if "public_workspace_anomaly_archive" in existing_tables:
        op.drop_table("public_workspace_anomaly_archive")
    if "public_workspace_watchlist_archive" in existing_tables:
        op.drop_table("public_workspace_watchlist_archive")
    if "public_workspace_ownership_backup" in existing_tables:
        op.drop_index("ix_pw_ownership_backup_table_col", table_name="public_workspace_ownership_backup")
        op.drop_table("public_workspace_ownership_backup")

    # 5. Remove the synthetic workspace user only if nothing references it.
    ws_id = conn.execute(
        sa.text("SELECT id FROM users WHERE email = :email"),
        {"email": WORKSPACE_EMAIL},
    ).scalar()
    if ws_id is None:
        return

    refs = 0
    for table, col in (
        ("bulk_uploads", "user_id"),
        ("predictions", "user_id"),
        ("watchlist_entries", "user_id"),
        ("anomaly_reviews", "user_id"),
        ("customer_data_disputes", "user_id"),
        ("customer_data_disputes", "reviewed_by"),
        ("prediction_outcomes", "updated_by"),
        ("audit_logs", "user_id"),
    ):
        refs += conn.execute(
            sa.text(f"SELECT count(*) FROM {table} WHERE {col} = :ws_id"),
            {"ws_id": ws_id},
        ).scalar() or 0

    if refs == 0:
        conn.execute(sa.text("DELETE FROM users WHERE id = :ws_id"), {"ws_id": ws_id})
