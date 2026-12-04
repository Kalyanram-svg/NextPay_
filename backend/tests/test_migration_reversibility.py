"""Reversibility and data-preservation tests for migration chain e6f8a0b2c4d6 -> f7a9b1c3d5e7 -> f1a2b3c4d5e6.

Verifies on PostgreSQL:
  * Single linear Alembic head (f1a2b3c4d5e6) chained cleanly on top of f7a9b1c3d5e7.
  * Seeded realistic multi-user records (predictions, bulk_uploads, prediction_outcomes,
    overlapping watchlist_entries, overlapping anomaly_reviews, customer_data_disputes,
    users, and audit_logs) at revision f7a9b1c3d5e7.
  * upgrade -> head: preserves all records, archives overlapping watchlist/anomaly rows
    without silent deletion, records original ownership mappings, leaves ADMIN & audit_logs intact,
    and creates public-workspace@nextpay.local with is_demo=False.
  * downgrade -> f7a9b1c3d5e7: restores exact original ownership mappings, archived rows
    (including original ids, user_ids, and timestamps), and cleans up migration helper artifacts
    while keeping rate_limits and users.is_demo/last_activity_at intact.
  * re-upgrade -> head: cleanly reproduces the consolidated workspace state.
"""
from datetime import datetime, timezone
import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from app.database import Base, engine

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _alembic_cfg() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


def _drop_all_tables():
    tables = (
        "rate_limits",
        "public_workspace_anomaly_archive",
        "public_workspace_watchlist_archive",
        "public_workspace_ownership_backup",
        "customer_data_disputes",
        "watchlist_entries",
        "anomaly_reviews",
        "prediction_outcomes",
        "predictions",
        "bulk_uploads",
        "audit_logs",
        "users",
        "model_versions",
        "alembic_version",
    )
    if engine.dialect.name == "mysql":
        with engine.begin() as conn:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            try:
                for tbl in tables:
                    conn.execute(text(f"DROP TABLE IF EXISTS `{tbl}`"))
            finally:
                conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    else:
        with engine.begin() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS {', '.join(tables)} CASCADE"))


def _norm_ts(v):
    if v is not None and v.tzinfo is None:
        return v.replace(tzinfo=timezone.utc)
    return v


def _norm_json(v):
    return json.loads(v) if isinstance(v, str) else v


def _snapshot(conn) -> dict:
    return {
        "users": [
            (r[0], r[1], r[2], _norm_json(r[3]))
            for r in conn.execute(text("SELECT id, email, role, settings FROM users ORDER BY id")).fetchall()
        ],
        "bulk_uploads": conn.execute(
            text("SELECT id, user_id, file_name, total_records, valid_records FROM bulk_uploads ORDER BY id")
        ).fetchall(),
        "predictions": conn.execute(
            text("SELECT id, user_id, customer_reference, default_probability, predicted_class, risk_category, bulk_upload_id FROM predictions ORDER BY id")
        ).fetchall(),
        "prediction_outcomes": conn.execute(
            text("SELECT id, prediction_id, outcome, note, updated_by FROM prediction_outcomes ORDER BY id")
        ).fetchall(),
        "watchlist_entries": [
            (r[0], r[1], r[2], _norm_ts(r[3]))
            for r in conn.execute(text("SELECT id, user_id, customer_reference, created_at FROM watchlist_entries ORDER BY id")).fetchall()
        ],
        "anomaly_reviews": [
            (r[0], r[1], r[2], r[3], _norm_ts(r[4]))
            for r in conn.execute(text("SELECT id, user_id, prediction_id, anomaly_key, reviewed_at FROM anomaly_reviews ORDER BY id")).fetchall()
        ],
        "customer_data_disputes": conn.execute(
            text("SELECT id, user_id, prediction_id, customer_reference, disputed_field, original_value, reported_value, status, reviewed_by FROM customer_data_disputes ORDER BY id")
        ).fetchall(),
        "audit_logs": conn.execute(
            text("SELECT id, user_id, activity_type, reference_id, status FROM audit_logs ORDER BY id")
        ).fetchall(),
    }


def _insert_and_get_id(conn, sql_pg: str, sql_my: str, params: dict | None = None) -> int:
    if engine.dialect.name == "mysql":
        res = conn.execute(text(sql_my), params or {})
        return int(res.lastrowid)
    return int(conn.execute(text(sql_pg), params or {}).scalar())


def test_migration_chain_is_single_linear_head_and_reversible_to_e6():
    cfg = _alembic_cfg()
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == ["f1a2b3c4d5e6"]
    revs = [r.revision for r in script.walk_revisions("base", "heads")]
    assert revs[:3] == ["f1a2b3c4d5e6", "f7a9b1c3d5e7", "e6f8a0b2c4d6"]

    try:
        _drop_all_tables()
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "f1a2b3c4d5e6"
            insp = inspect(conn)
            assert "rate_limits" in set(insp.get_table_names())
            user_cols = {c["name"] for c in insp.get_columns("users")}
            assert {"is_demo", "last_activity_at"} <= user_cols

        command.downgrade(cfg, "e6f8a0b2c4d6")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "e6f8a0b2c4d6"
            insp = inspect(conn)
            assert "rate_limits" not in set(insp.get_table_names())
            user_cols = {c["name"] for c in insp.get_columns("users")}
            assert "is_demo" not in user_cols
            assert "last_activity_at" not in user_cols

        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "f1a2b3c4d5e6"
    finally:
        _drop_all_tables()
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)"))
            conn.execute(text("INSERT INTO alembic_version VALUES ('test')"))


def test_public_workspace_migration_upgrade_downgrade_reupgrade():
    cfg = _alembic_cfg()
    try:
        # Reset test DB to clean pre-workspace state and walk Alembic up to f7a9b1c3d5e7.
        _drop_all_tables()
        command.upgrade(cfg, "f7a9b1c3d5e7")

        # Seed realistic pre-migration data across 2 USER accounts + 1 ADMIN account.
        t_w1 = datetime(2026, 11, 1, 8, 0, tzinfo=timezone.utc)
        t_w2 = datetime(2026, 11, 5, 12, 30, tzinfo=timezone.utc)
        t_w3 = datetime(2026, 11, 6, 9, 15, tzinfo=timezone.utc)
        t_wa = datetime(2026, 11, 7, 10, 0, tzinfo=timezone.utc)
        t_a1 = datetime(2026, 11, 2, 10, 0, tzinfo=timezone.utc)
        t_a2 = datetime(2026, 11, 4, 16, 45, tzinfo=timezone.utc)
        t_a3 = datetime(2026, 11, 6, 11, 20, tzinfo=timezone.utc)
        t_aa = datetime(2026, 11, 7, 11, 0, tzinfo=timezone.utc)
        bind_ts = lambda dt: dt.replace(tzinfo=None) if engine.dialect.name == "mysql" else dt  # noqa: E731

        with engine.begin() as conn:
            mv_id = _insert_and_get_id(
                conn,
                "INSERT INTO model_versions (model_name, model_version, artifact_filename, artifact_checksum, threshold, metadata) "
                "VALUES ('Random Forest + SMOTENC', '1.0.0', 'credit_default_best_model_final.pkl', "
                "'ef00ea536cab988eaaddd66de61179ed5b93941a20d71c21df8b89a40de4ee0b', 0.5, '{}'::jsonb) RETURNING id",
                "INSERT INTO model_versions (model_name, model_version, artifact_filename, artifact_checksum, threshold, metadata) "
                "VALUES ('Random Forest + SMOTENC', '1.0.0', 'credit_default_best_model_final.pkl', "
                "'ef00ea536cab988eaaddd66de61179ed5b93941a20d71c21df8b89a40de4ee0b', 0.5, '{}')",
            )

            u1 = _insert_and_get_id(
                conn,
                "INSERT INTO users (email, full_name, password_hash, is_active, role, settings) "
                "VALUES ('nextpay-demo@local.invalid', 'NextPay Demo User', '!locked!', true, 'USER', CAST(:s AS jsonb)) RETURNING id",
                "INSERT INTO users (email, full_name, password_hash, is_active, role, settings) "
                "VALUES ('nextpay-demo@local.invalid', 'NextPay Demo User', '!locked!', 1, 'USER', :s)",
                {"s": json.dumps({"risk_low_max": 0.25, "risk_medium_max": 0.65})},
            )
            u2 = _insert_and_get_id(
                conn,
                "INSERT INTO users (email, full_name, password_hash, is_active, role, settings) "
                "VALUES ('analyst.two@example.com', 'Analyst Two', '!locked!', true, 'USER', '{}'::jsonb) RETURNING id",
                "INSERT INTO users (email, full_name, password_hash, is_active, role, settings) "
                "VALUES ('analyst.two@example.com', 'Analyst Two', '!locked!', 1, 'USER', '{}')",
            )
            admin_id = _insert_and_get_id(
                conn,
                "INSERT INTO users (email, full_name, password_hash, is_active, role, settings) "
                "VALUES ('admin@example.com', 'Admin User', '!locked!', true, 'ADMIN', '{}'::jsonb) RETURNING id",
                "INSERT INTO users (email, full_name, password_hash, is_active, role, settings) "
                "VALUES ('admin@example.com', 'Admin User', '!locked!', 1, 'ADMIN', '{}')",
            )

            bu1 = _insert_and_get_id(
                conn,
                "INSERT INTO bulk_uploads (user_id, file_name, total_records, valid_records, invalid_records, default_count, non_default_count, processing_status, error_rows) "
                "VALUES (:u, 'batch_u1.csv', 1, 1, 0, 1, 0, 'completed', '[]'::jsonb) RETURNING id",
                "INSERT INTO bulk_uploads (user_id, file_name, total_records, valid_records, invalid_records, default_count, non_default_count, processing_status, error_rows) "
                "VALUES (:u, 'batch_u1.csv', 1, 1, 0, 1, 0, 'completed', '[]')",
                {"u": u1},
            )
            bu2 = _insert_and_get_id(
                conn,
                "INSERT INTO bulk_uploads (user_id, file_name, total_records, valid_records, invalid_records, default_count, non_default_count, processing_status, error_rows) "
                "VALUES (:u, 'batch_u2.csv', 1, 1, 0, 0, 1, 'completed', '[]'::jsonb) RETURNING id",
                "INSERT INTO bulk_uploads (user_id, file_name, total_records, valid_records, invalid_records, default_count, non_default_count, processing_status, error_rows) "
                "VALUES (:u, 'batch_u2.csv', 1, 1, 0, 0, 1, 'completed', '[]')",
                {"u": u2},
            )

            p1 = _insert_and_get_id(
                conn,
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id, bulk_upload_id) "
                "VALUES (:u, 'CUST-SHARED-1', '{\"LIMIT_BAL\": 50000}'::jsonb, '{}'::jsonb, NULL, 0.81, 1, 'High', 0.5, :mv, :bu) RETURNING id",
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id, bulk_upload_id) "
                "VALUES (:u, 'CUST-SHARED-1', '{\"LIMIT_BAL\": 50000}', '{}', NULL, 0.81, 1, 'High', 0.5, :mv, :bu)",
                {"u": u1, "mv": mv_id, "bu": bu1},
            )
            p2 = _insert_and_get_id(
                conn,
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id, bulk_upload_id) "
                "VALUES (:u, 'CUST-SHARED-2', '{\"LIMIT_BAL\": 80000}'::jsonb, '{}'::jsonb, NULL, 0.14, 0, 'Low', 0.5, :mv, :bu) RETURNING id",
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id, bulk_upload_id) "
                "VALUES (:u, 'CUST-SHARED-2', '{\"LIMIT_BAL\": 80000}', '{}', NULL, 0.14, 0, 'Low', 0.5, :mv, :bu)",
                {"u": u2, "mv": mv_id, "bu": bu2},
            )
            p_admin = _insert_and_get_id(
                conn,
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id) "
                "VALUES (:u, 'ADM-CUST-1', '{\"LIMIT_BAL\": 120000}'::jsonb, '{}'::jsonb, NULL, 0.55, 1, 'Medium', 0.5, :mv) RETURNING id",
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id) "
                "VALUES (:u, 'ADM-CUST-1', '{\"LIMIT_BAL\": 120000}', '{}', NULL, 0.55, 1, 'Medium', 0.5, :mv)",
                {"u": admin_id, "mv": mv_id},
            )

            conn.execute(
                text("INSERT INTO prediction_outcomes (prediction_id, outcome, note, updated_by) VALUES (:p, 'DEFAULTED', 'Confirmed default', :u)"),
                {"p": p1, "u": u1},
            )
            conn.execute(
                text("INSERT INTO prediction_outcomes (prediction_id, outcome, note, updated_by) VALUES (:p, 'PAID', 'Settled on time', :u)"),
                {"p": p2, "u": u2},
            )

            # Overlapping watchlist rows (u1 and u2 both bookmarked CUST-SHARED-1 at different times).
            w1 = _insert_and_get_id(
                conn,
                "INSERT INTO watchlist_entries (user_id, customer_reference, created_at) VALUES (:u, 'CUST-SHARED-1', :ts) RETURNING id",
                "INSERT INTO watchlist_entries (user_id, customer_reference, created_at) VALUES (:u, 'CUST-SHARED-1', :ts)",
                {"u": u1, "ts": bind_ts(t_w1)},
            )
            w2 = _insert_and_get_id(
                conn,
                "INSERT INTO watchlist_entries (user_id, customer_reference, created_at) VALUES (:u, 'CUST-SHARED-1', :ts) RETURNING id",
                "INSERT INTO watchlist_entries (user_id, customer_reference, created_at) VALUES (:u, 'CUST-SHARED-1', :ts)",
                {"u": u2, "ts": bind_ts(t_w2)},
            )
            conn.execute(
                text("INSERT INTO watchlist_entries (user_id, customer_reference, created_at) VALUES (:u, 'CUST-SHARED-2', :ts)"),
                {"u": u2, "ts": bind_ts(t_w3)},
            )
            conn.execute(
                text("INSERT INTO watchlist_entries (user_id, customer_reference, created_at) VALUES (:u, 'ADM-CUST-1', :ts)"),
                {"u": admin_id, "ts": bind_ts(t_wa)},
            )

            # Overlapping anomaly review rows (u1 and u2 both reviewed BILL_INCREASE:May on p1).
            ar1 = _insert_and_get_id(
                conn,
                "INSERT INTO anomaly_reviews (user_id, prediction_id, anomaly_key, reviewed_at) VALUES (:u, :p, 'BILL_INCREASE:May', :ts) RETURNING id",
                "INSERT INTO anomaly_reviews (user_id, prediction_id, anomaly_key, reviewed_at) VALUES (:u, :p, 'BILL_INCREASE:May', :ts)",
                {"u": u1, "p": p1, "ts": bind_ts(t_a1)},
            )
            ar2 = _insert_and_get_id(
                conn,
                "INSERT INTO anomaly_reviews (user_id, prediction_id, anomaly_key, reviewed_at) VALUES (:u, :p, 'BILL_INCREASE:May', :ts) RETURNING id",
                "INSERT INTO anomaly_reviews (user_id, prediction_id, anomaly_key, reviewed_at) VALUES (:u, :p, 'BILL_INCREASE:May', :ts)",
                {"u": u2, "p": p1, "ts": bind_ts(t_a2)},
            )
            conn.execute(
                text("INSERT INTO anomaly_reviews (user_id, prediction_id, anomaly_key, reviewed_at) VALUES (:u, :p, 'ZERO_PAYMENT:Sep', :ts)"),
                {"u": u2, "p": p2, "ts": bind_ts(t_a3)},
            )
            conn.execute(
                text("INSERT INTO anomaly_reviews (user_id, prediction_id, anomaly_key, reviewed_at) VALUES (:u, :p, 'REPEATED_DELAYS', :ts)"),
                {"u": admin_id, "p": p_admin, "ts": bind_ts(t_aa)},
            )

            conn.execute(
                text(
                    "INSERT INTO customer_data_disputes (user_id, prediction_id, customer_reference, disputed_field, original_value, reported_value, dispute_category, description, status, reviewed_by) "
                    "VALUES (:u, :p, 'CUST-SHARED-1', 'BILL_AMT1', 50000, 42000, 'Incorrect Bill Amount', 'U1 dispute reviewed by U2', 'Resolved', :rev)"
                ),
                {"u": u1, "p": p1, "rev": u2},
            )
            conn.execute(
                text(
                    "INSERT INTO customer_data_disputes (user_id, prediction_id, customer_reference, disputed_field, original_value, reported_value, dispute_category, description, status, reviewed_by) "
                    "VALUES (:u, :p, 'CUST-SHARED-2', 'LIMIT_BAL', 80000, 100000, 'Incorrect Credit Limit', 'U2 open dispute', 'Received', NULL)"
                ),
                {"u": u2, "p": p2},
            )
            conn.execute(
                text(
                    "INSERT INTO customer_data_disputes (user_id, prediction_id, customer_reference, disputed_field, original_value, reported_value, dispute_category, description, status, reviewed_by) "
                    "VALUES (:u, :p, 'ADM-CUST-1', 'PAY_AMT1', 1000, 2000, 'Incorrect Payment Amount', 'Admin dispute', 'Under Review', :rev)"
                ),
                {"u": admin_id, "p": p_admin, "rev": admin_id},
            )

            conn.execute(text("INSERT INTO audit_logs (user_id, activity_type, reference_id, metadata, status) VALUES (:u, 'PREDICTION_CREATED', 'CUST-SHARED-1', '{}', 'SUCCESS')"), {"u": u1})
            conn.execute(text("INSERT INTO audit_logs (user_id, activity_type, reference_id, metadata, status) VALUES (:u, 'DISPUTE_RAISED', 'DSP-0002', '{}', 'SUCCESS')"), {"u": u2})
            conn.execute(text("INSERT INTO audit_logs (user_id, activity_type, reference_id, metadata, status) VALUES (NULL, 'MODEL_INTEGRITY_VERIFIED', NULL, '{}', 'SUCCESS')"))

        with engine.connect() as conn:
            before = _snapshot(conn)

        # ---- 1. UPGRADE ----
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "f1a2b3c4d5e6"
            ws_id = conn.execute(text("SELECT id FROM users WHERE email = 'public-workspace@nextpay.local'")).scalar()
            assert ws_id is not None
            ws_row = conn.execute(
                text("SELECT is_demo, settings FROM users WHERE id = :w"), {"w": ws_id}
            ).one()
            assert ws_row[0] in (False, 0)
            assert _norm_json(ws_row[1]) == {"risk_low_max": 0.25, "risk_medium_max": 0.65}

            after_up = _snapshot(conn)
            # Users: 3 originals preserved + 1 workspace user; audit_logs: 100% untouched.
            assert len(after_up["users"]) == 4
            assert after_up["audit_logs"] == before["audit_logs"]
            # Predictions, bulk_uploads, outcomes, disputes: exact counts preserved, USER rows migrated, ADMIN rows untouched.
            assert len(after_up["predictions"]) == 3
            assert {r[2]: r[1] for r in after_up["predictions"]} == {
                "CUST-SHARED-1": ws_id,
                "CUST-SHARED-2": ws_id,
                "ADM-CUST-1": admin_id,
            }
            assert len(after_up["bulk_uploads"]) == 2
            assert all(r[1] == ws_id for r in after_up["bulk_uploads"])
            assert [r[4] for r in after_up["prediction_outcomes"]] == [ws_id, ws_id]
            assert [(r[3], r[1], r[8]) for r in after_up["customer_data_disputes"]] == [
                ("CUST-SHARED-1", ws_id, ws_id),
                ("CUST-SHARED-2", ws_id, None),
                ("ADM-CUST-1", admin_id, admin_id),
            ]

            # Watchlist: 2 shared + 1 admin active; overlapping w2 preserved losslessly in archive.
            assert len(after_up["watchlist_entries"]) == 3
            wl_archive = [
                (r[0], r[1], r[2], _norm_ts(r[3]), r[4])
                for r in conn.execute(
                    text("SELECT original_id, original_user_id, customer_reference, original_created_at, merged_into_id FROM public_workspace_watchlist_archive")
                ).fetchall()
            ]
            assert wl_archive == [(w2, u2, "CUST-SHARED-1", t_w2, w1)]

            # Anomaly reviews: 2 shared + 1 admin active; overlapping ar2 preserved losslessly in archive.
            assert len(after_up["anomaly_reviews"]) == 3
            ar_archive = [
                (r[0], r[1], r[2], r[3], _norm_ts(r[4]), r[5])
                for r in conn.execute(
                    text("SELECT original_id, original_user_id, prediction_id, anomaly_key, original_reviewed_at, merged_into_id FROM public_workspace_anomaly_archive")
                ).fetchall()
            ]
            assert ar_archive == [(ar2, u2, p1, "BILL_INCREASE:May", t_a2, ar1)]

        # ---- 2. DOWNGRADE (must restore exact pre-workspace state at f7a9b1c3d5e7) ----
        command.downgrade(cfg, "f7a9b1c3d5e7")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "f7a9b1c3d5e7"
            tables = set(inspect(conn).get_table_names())
            assert "rate_limits" in tables
            assert "public_workspace_ownership_backup" not in tables
            assert "public_workspace_watchlist_archive" not in tables
            assert "public_workspace_anomaly_archive" not in tables
            after_down = _snapshot(conn)
            assert after_down == before

        # ---- 3. RE-UPGRADE ----
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "f1a2b3c4d5e6"
            ws_id2 = conn.execute(text("SELECT id FROM users WHERE email = 'public-workspace@nextpay.local'")).scalar()
            after_reup = _snapshot(conn)
            assert len(after_reup["users"]) == 4
            assert after_reup["audit_logs"] == before["audit_logs"]
            assert len(after_reup["predictions"]) == 3
            assert len(after_reup["watchlist_entries"]) == 3
            assert len(after_reup["anomaly_reviews"]) == 3
            assert all(r[1] == ws_id2 for r in after_reup["bulk_uploads"])
            assert conn.execute(text("SELECT count(*) FROM public_workspace_watchlist_archive")).scalar() == 1
            assert conn.execute(text("SELECT count(*) FROM public_workspace_anomaly_archive")).scalar() == 1
    finally:
        # Restore standard Base.metadata schema expected by conftest.py for subsequent pytest tests.
        _drop_all_tables()
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)"))
            conn.execute(text("INSERT INTO alembic_version VALUES ('test')"))


def test_downgrade_preserves_new_workspace_records_while_restoring_originals():
    cfg = _alembic_cfg()
    try:
        _drop_all_tables()
        command.upgrade(cfg, "f7a9b1c3d5e7")

        with engine.begin() as conn:
            mv_id = _insert_and_get_id(
                conn,
                "INSERT INTO model_versions (model_name, model_version, artifact_filename, artifact_checksum, threshold, metadata) "
                "VALUES ('Random Forest + SMOTENC', '1.0.0', 'credit_default_best_model_final.pkl', "
                "'ef00ea536cab988eaaddd66de61179ed5b93941a20d71c21df8b89a40de4ee0b', 0.5, '{}'::jsonb) RETURNING id",
                "INSERT INTO model_versions (model_name, model_version, artifact_filename, artifact_checksum, threshold, metadata) "
                "VALUES ('Random Forest + SMOTENC', '1.0.0', 'credit_default_best_model_final.pkl', "
                "'ef00ea536cab988eaaddd66de61179ed5b93941a20d71c21df8b89a40de4ee0b', 0.5, '{}')",
            )
            u1 = _insert_and_get_id(
                conn,
                "INSERT INTO users (email, full_name, password_hash, is_active, role, settings) "
                "VALUES ('orig@example.com', 'Orig', '!locked!', true, 'USER', '{}'::jsonb) RETURNING id",
                "INSERT INTO users (email, full_name, password_hash, is_active, role, settings) "
                "VALUES ('orig@example.com', 'Orig', '!locked!', 1, 'USER', '{}')",
            )
            p_orig = _insert_and_get_id(
                conn,
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id) "
                "VALUES (:u, 'ORIG-1', '{\"LIMIT_BAL\": 50000}'::jsonb, '{}'::jsonb, NULL, 0.25, 0, 'Low', 0.5, :mv) RETURNING id",
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id) "
                "VALUES (:u, 'ORIG-1', '{\"LIMIT_BAL\": 50000}', '{}', NULL, 0.25, 0, 'Low', 0.5, :mv)",
                {"u": u1, "mv": mv_id},
            )

        command.upgrade(cfg, "head")

        # Insert a brand-new prediction created while on the shared public workspace.
        with engine.begin() as conn:
            ws_id = conn.execute(text("SELECT id FROM users WHERE email = 'public-workspace@nextpay.local'")).scalar()
            p_new = _insert_and_get_id(
                conn,
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id) "
                "VALUES (:w, 'NEW-WS-1', '{\"LIMIT_BAL\": 90000}'::jsonb, '{}'::jsonb, NULL, 0.72, 1, 'High', 0.5, :mv) RETURNING id",
                "INSERT INTO predictions (user_id, customer_reference, original_input_data, engineered_features, explanation, default_probability, predicted_class, risk_category, threshold_used, model_version_id) "
                "VALUES (:w, 'NEW-WS-1', '{\"LIMIT_BAL\": 90000}', '{}', NULL, 0.72, 1, 'High', 0.5, :mv)",
                {"w": ws_id, "mv": mv_id},
            )

        command.downgrade(cfg, "f7a9b1c3d5e7")

        with engine.connect() as conn:
            assert conn.execute(text("SELECT user_id FROM predictions WHERE id = :id"), {"id": p_orig}).scalar() == u1
            assert conn.execute(text("SELECT user_id FROM predictions WHERE id = :id"), {"id": p_new}).scalar() == ws_id
            assert conn.execute(text("SELECT count(*) FROM predictions")).scalar() == 2
    finally:
        _drop_all_tables()
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)"))
            conn.execute(text("INSERT INTO alembic_version VALUES ('test')"))
