"""MySQL / TiDB Cloud compatibility tests (dialect DDL, TLS config, UTCDateTime, SQL compilation, and parity)."""
from datetime import datetime, timedelta, timezone
import ssl
from types import SimpleNamespace

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import delete, select, tuple_
from sqlalchemy.dialects import mysql
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.schema import CreateTable

from app.config import BACKEND_DIR, Settings
from app.database import Base, build_engine_kwargs, build_mysql_ssl_context, is_mysql_url
from app.models import CustomerDataDispute, ModelVersion, Prediction, RateLimit, UTCDateTime, User
from app.services import report_service
from app.utils.timezones import resolve_tz
from tests.conftest import validate_test_database_url


def test_is_mysql_url_detection():
    assert is_mysql_url("mysql+pymysql://u:p@gateway01.ap-southeast-1.prod.aws.tidbcloud.com:4000/nextpay") is True
    assert is_mysql_url("postgresql+psycopg://u:p@localhost:5432/creditshield_test") is False


def test_tidb_tls_context_and_pool_settings(tmp_path):
    url = "mysql+pymysql://user:pass@gateway01.ap-southeast-1.prod.aws.tidbcloud.com:4000/nextpay"

    # 1. Default remote host falls back to certifi Mozilla CA bundle + pool_recycle=300
    s_default = Settings(DATABASE_URL=url, DB_SSL_CA=None, DB_SSL_CA_PEM=None, DB_SSL_VERIFY=True)
    kwargs = build_engine_kwargs(url, s_default)
    assert kwargs["pool_recycle"] == 300
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["connect_args"]["connect_timeout"] == 10
    assert kwargs["connect_args"]["charset"] == "utf8mb4"
    assert isinstance(kwargs["connect_args"]["ssl"], ssl.SSLContext)
    assert kwargs["connect_args"]["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert kwargs["connect_args"]["ssl"].check_hostname is True

    # 2. DB_SSL_CA_PEM uses in-memory cadata (requires no file on Vercel)
    ca_file = BACKEND_DIR / "certs" / "ca.pem"
    if ca_file.exists():
        pem_text = ca_file.read_text(encoding="utf-8")
        s_pem = Settings(DATABASE_URL=url, DB_SSL_CA_PEM=pem_text.replace("\n", "\\n"))
        ctx_pem = build_mysql_ssl_context(s_pem, url)
        assert isinstance(ctx_pem, ssl.SSLContext)
        assert ctx_pem.verify_mode == ssl.CERT_REQUIRED

    # 3. Missing explicit DB_SSL_CA fails loudly instead of silently disabling TLS
    s_missing = Settings(DATABASE_URL=url, DB_SSL_CA=str(tmp_path / "missing_ca.pem"))
    with pytest.raises(FileNotFoundError):
        build_mysql_ssl_context(s_missing, url)

    # 4. Local MySQL host without explicit CA does not force TLS
    local_url = "mysql+pymysql://creditshield:creditshield@localhost:3306/creditshield_test"
    assert build_mysql_ssl_context(Settings(DATABASE_URL=local_url), local_url) is None


def test_mysql_ddl_uses_json_double_datetime6_and_valid_boolean_defaults():
    dialect = mysql.dialect()
    for name, table in Base.metadata.tables.items():
        ddl = str(CreateTable(table).compile(dialect=dialect))
        assert "JSONB" not in ddl, name
        assert "DEFAULT 'false'" not in ddl, name

    pred_ddl = str(CreateTable(Prediction.__table__).compile(dialect=dialect))
    assert "original_input_data JSON NOT NULL" in pred_ddl
    assert "engineered_features JSON NOT NULL" in pred_ddl
    assert "explanation JSON" in pred_ddl
    assert "default_probability DOUBLE NOT NULL" in pred_ddl
    assert "threshold_used DOUBLE NOT NULL" in pred_ddl
    assert "created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)" in pred_ddl

    mv_ddl = str(CreateTable(ModelVersion.__table__).compile(dialect=dialect))
    assert "threshold DOUBLE NOT NULL" in mv_ddl

    disp_ddl = str(CreateTable(CustomerDataDispute.__table__).compile(dialect=dialect))
    assert "original_value DOUBLE NOT NULL" in disp_ddl
    assert "reported_value DOUBLE NOT NULL" in disp_ddl
    assert "verified_value DOUBLE" in disp_ddl

    user_ddl = str(CreateTable(User.__table__).compile(dialect=dialect))
    assert "is_demo BOOL NOT NULL DEFAULT false" in user_ddl


def test_utcdatetime_type_decorator_roundtrip_and_microseconds():
    dt_type = UTCDateTime()
    my_dialect = mysql.dialect()
    pg_dialect = SimpleNamespace(name="postgresql")

    # Non-UTC aware datetime (+05:30) is normalized to naive UTC for MySQL DATETIME(6)
    ist = timezone(timedelta(hours=5, minutes=30))
    aware_ist = datetime(2026, 11, 18, 0, 30, 15, 654321, tzinfo=ist)
    bound_my = dt_type.process_bind_param(aware_ist, my_dialect)
    assert bound_my == datetime(2026, 11, 17, 19, 0, 15, 654321)
    assert bound_my.tzinfo is None

    # PostgreSQL keeps aware datetime unchanged
    assert dt_type.process_bind_param(aware_ist, pg_dialect) == aware_ist

    # Naive datetime returned by PyMySQL is restored as timezone-aware UTC
    restored = dt_type.process_result_value(bound_my, my_dialect)
    assert restored == datetime(2026, 11, 17, 19, 0, 15, 654321, tzinfo=timezone.utc)
    assert restored.tzinfo == timezone.utc


def test_report_local_handles_naive_utc_safely():
    naive_utc = datetime(2026, 11, 17, 19, 0, 0)
    assert report_service._local(naive_utc, "Asia/Kolkata") == "18 Nov 2026, 00:30 IST"
    assert report_service._local(None, "Asia/Kolkata") == "-"


def test_mysql_rate_limit_and_cleanup_sql_compilation():
    dialect = mysql.dialect()
    now = datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)
    stmt = mysql_insert(RateLimit).values(
        bucket_key="read:ip:abc:60",
        window_start=now,
        request_count=1,
        expires_at=now + timedelta(days=2),
    ).on_duplicate_key_update(
        request_count=RateLimit.request_count + 1,
        expires_at=now + timedelta(days=2),
    )
    compiled_upsert = str(stmt.compile(dialect=dialect))
    assert "ON DUPLICATE KEY UPDATE" in compiled_upsert
    assert "ON CONFLICT" not in compiled_upsert
    assert "RETURNING" not in compiled_upsert

    del_stmt = delete(RateLimit).where(
        tuple_(RateLimit.bucket_key, RateLimit.window_start).in_([("k1", now), ("k2", now)])
    )
    compiled_del = str(del_stmt.compile(dialect=dialect))
    assert "LIMIT" not in compiled_del
    assert "SKIP LOCKED" not in compiled_del


def test_alembic_mysql_offline_ddl_generations(monkeypatch):
    import io
    import contextlib

    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://u:p@localhost:3306/creditshield_test")
    from app.config import get_settings
    get_settings.cache_clear()
    try:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            command.upgrade(cfg, "f7a9b1c3d5e7", sql=True)
        sql = buf.getvalue()
        assert "JSONB" not in sql
        assert "DATETIME(6)" in sql
        assert "DOUBLE" in sql
        assert "CURRENT_TIMESTAMP(6)" in sql
        assert "JSON_UNQUOTE(JSON_EXTRACT(metadata, '$.sklearn_version_saved'))" in sql
    finally:
        get_settings.cache_clear()


def test_resolve_tz_without_pg_catalog_dependency():
    assert resolve_tz("Asia/Calcutta") == "Asia/Kolkata"
    assert resolve_tz("UTC") == "UTC"


def test_guard_rejects_tidb_cloud_and_neon_urls():
    with pytest.raises(RuntimeError, match="TiDB Cloud"):
        validate_test_database_url("mysql+pymysql://u:p@gateway01.ap-southeast-1.prod.aws.tidbcloud.com:4000/creditshield_test")
    with pytest.raises(RuntimeError, match="Neon"):
        validate_test_database_url("postgresql+psycopg://u:p@ep-cool-host.us-east-2.aws.neon.tech/creditshield_test")


def test_migration_script_normalization_and_double_precision():
    from decimal import Decimal
    import importlib.util
    import json
    from sqlalchemy import Column, MetaData, Table
    from sqlalchemy.dialects import mysql as mysql_dialect

    spec = importlib.util.spec_from_file_location(
        "migrate_pg_to_tidb", BACKEND_DIR / "scripts" / "migrate_pg_to_tidb.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # 1. All 7 JSON columns across all 5 tables preserve dict/list (never double-encoded strings)
    from app.models import AuditLog, BulkUpload, ModelVersion
    json_cases = [
        (User.__table__, {"id": 1, "email": "a@b.com", "full_name": None, "password_hash": "x", "is_active": True, "role": "USER", "is_demo": False, "last_activity_at": None, "settings": {"risk_low_max": 0.3}, "created_at": datetime(2026, 12, 4, tzinfo=timezone.utc), "updated_at": datetime(2026, 12, 4, tzinfo=timezone.utc)}, "settings", {"risk_low_max": 0.3}),
        (ModelVersion.__table__, {"id": 1, "model_name": "RF", "model_version": "1.0", "artifact_filename": "a.pkl", "artifact_checksum": "a" * 64, "threshold": 0.5, "metadata": {"classes": [0, 1]}, "created_at": datetime(2026, 12, 4, tzinfo=timezone.utc), "sklearn_version": "1.8.0", "last_verified_at": None, "last_verification_status": None}, "metadata", {"classes": [0, 1]}),
        (BulkUpload.__table__, {"id": 1, "user_id": 1, "file_name": "x.csv", "total_records": 1, "valid_records": 0, "invalid_records": 1, "default_count": 0, "non_default_count": 0, "processing_status": "failed", "error_rows": [{"row_number": 2, "errors": ["bad"]}], "processing_ms": 5, "created_at": datetime(2026, 12, 4, tzinfo=timezone.utc)}, "error_rows", [{"row_number": 2, "errors": ["bad"]}]),
        (AuditLog.__table__, {"id": 1, "user_id": 1, "activity_type": "LOGIN", "reference_id": None, "entity_type": "user", "status": "SUCCESS", "metadata": {"via": "cli"}, "created_at": datetime(2026, 12, 4, tzinfo=timezone.utc)}, "metadata", {"via": "cli"}),
    ]
    bind_proc = mysql_dialect.JSON().bind_processor(mysql_dialect.dialect())
    for tbl, row_data, col_name, expected_obj in json_cases:
        norm = mod._normalize_row(row_data, tbl, target_is_mysql=True)
        assert isinstance(norm[col_name], (dict, list))
        assert norm[col_name] == expected_obj
        # Passing through SQLAlchemy's JSON bind processor must serialize ONCE, not twice
        bound_once = bind_proc(norm[col_name])
        assert json.loads(bound_once) == expected_obj
        # Even if source yielded a JSON string, _normalize_row decodes it so bind_proc never double-encodes
        norm_from_str = mod._normalize_row({**row_data, col_name: json.dumps(expected_obj)}, tbl, target_is_mysql=True)
        assert norm_from_str[col_name] == expected_obj
        assert json.loads(bind_proc(norm_from_str[col_name])) == expected_obj

    # Prediction's 3 JSON columns (original_input_data, engineered_features, explanation)
    pred_row = {
        "id": 42,
        "user_id": 1,
        "customer_reference": "REF-42",
        "original_input_data": {"LIMIT_BAL": 80000, "BILL_AMT1": 76500},
        "engineered_features": {"PAY_TO_BILL_RATIO": None, "AVG_BILL_AMT": 55325.0},
        "explanation": {"base_value": 0.5000398583290534, "contributions": [{"feature": "PAY_0", "value": 0.123}]},
        "default_probability": 0.049408332925107275,
        "predicted_class": 0,
        "risk_category": "Low",
        "threshold_used": 0.5,
        "model_version_id": 1,
        "bulk_upload_id": None,
        "created_at": datetime(2026, 11, 17, 19, 0, 15, 654321, tzinfo=timezone.utc),
    }
    norm_pred = mod._normalize_row(pred_row, Prediction.__table__, target_is_mysql=True)
    for jcol in ("original_input_data", "engineered_features", "explanation"):
        assert isinstance(norm_pred[jcol], dict)
        assert json.loads(bind_proc(norm_pred[jcol])) == pred_row[jcol]
    assert norm_pred["created_at"] == datetime(2026, 11, 17, 19, 0, 15, 654321)
    assert norm_pred["created_at"].tzinfo is None

    # 2. Strict JSON comparison rejects strings (never accepts double-encoded JSON string as valid)
    assert mod._compare_values(pred_row["original_input_data"], norm_pred["original_input_data"], expect_json=True)
    assert not mod._compare_values(pred_row["original_input_data"], json.dumps(pred_row["original_input_data"]), expect_json=True)
    assert not mod._compare_values(json.dumps(pred_row["original_input_data"]), json.dumps(pred_row["original_input_data"]), expect_json=True)
    assert not mod._compare_values(pred_row["original_input_data"], json.dumps(pred_row["original_input_data"]))

    # 3. Reflected MySQL DOUBLE(asdecimal=True) coercion preserves >10 decimal places
    reflected = MetaData()
    tbl_ref = Table(
        "predictions",
        reflected,
        Column("default_probability", mysql_dialect.DOUBLE(asdecimal=True)),
        Column("threshold_used", mysql_dialect.FLOAT(asdecimal=True)),
    )
    mod._coerce_reflected_float_columns(reflected)
    assert tbl_ref.c.default_probability.type.asdecimal is False
    assert tbl_ref.c.threshold_used.type.asdecimal is False
    res_proc = tbl_ref.c.default_probability.type.result_processor(mysql_dialect.dialect(), None)
    val_18_digits = 0.049408332925107275
    roundtripped = res_proc(val_18_digits) if res_proc else val_18_digits
    assert isinstance(roundtripped, float)
    assert abs(roundtripped - val_18_digits) < 1e-15
    assert mod._compare_values(val_18_digits, roundtripped)
    assert not mod._compare_values(val_18_digits, Decimal("0.0494083329"))
    assert mod._compare_values(pred_row["created_at"], norm_pred["created_at"])


def test_verify_consistency_tidb_error_1235_readonly_fallback(monkeypatch):
    import importlib.util
    from sqlalchemy import create_engine, event as sa_event, text
    from sqlalchemy.exc import DBAPIError

    spec = importlib.util.spec_from_file_location(
        "vpc", BACKEND_DIR / "scripts" / "verify_prediction_consistency.py"
    )
    vpc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vpc)

    # Real SQLAlchemy Connection/Session simulating TiDB Error 1235 on SET SESSION TRANSACTION READ ONLY
    sqlite_eng = create_engine("sqlite:///:memory:")
    with sqlite_eng.begin() as c:
        c.execute(text("CREATE TABLE t (id INTEGER PRIMARY KEY, val INTEGER)"))
        c.execute(text("INSERT INTO t VALUES (1, 10)"))

    @sa_event.listens_for(sqlite_eng, "before_cursor_execute")
    def _simulate_tidb_1235(_conn, _cursor, statement, _params, _ctx, _many):
        if "SET SESSION TRANSACTION READ ONLY" in statement:
            raise DBAPIError(
                statement,
                {},
                Exception(1235, "function READ ONLY has only noop implementation in tidb now"),
            )

    monkeypatch.setattr(sqlite_eng.dialect, "name", "mysql")

    with vpc.readonly_session(sqlite_eng) as db:
        assert db.execute(text("SELECT val FROM t WHERE id = 1")).scalar() == 10
        with pytest.raises(RuntimeError, match="write statements are blocked"):
            db.execute(text("UPDATE t SET val = 99 WHERE id = 1"))
        db.add(User(email="blocked@example.com", password_hash="x", settings={}))
        with pytest.raises(RuntimeError, match="session flush is blocked"):
            db.flush()

    with sqlite_eng.connect() as c:
        assert c.execute(text("SELECT val FROM t WHERE id = 1")).scalar() == 10
    sqlite_eng.dispose()

