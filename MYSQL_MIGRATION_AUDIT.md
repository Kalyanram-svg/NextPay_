# NextPay — Neon PostgreSQL to TiDB Cloud (MySQL-Compatible) Migration Audit

> **Status:** Audit Only (No application source code, database schemas, ML artifacts, or deployments were modified.)
> **Branch:** `feature/mysql-migration`
> **Target Stack:** FastAPI + SQLAlchemy 2.1.9 + Alembic 1.20.1 + PyMySQL (`mysql+pymysql://`) on TiDB Cloud (TLS-enabled)

---

## Executive Summary

A full repository audit of `NextPay-github-sync` confirms that:
1. **Frontend UI & ML Core are database-agnostic**: The React/Vite frontend (`frontend/`), the 23 Risk Assessment input fields (`frontend/src/utils/fields.js`, `backend/app/schemas.py`, `backend/app/ml/feature_engineering.py`), and the Random Forest + SMOTENC + SHAP pipeline (`backend/app/ml/model_loader.py`, `backend/app/ml/credit_default_preprocessing.py`, `backend/artifacts/credit_default_best_model_final.pkl`) have no direct dependency on PostgreSQL.
2. **Backend persistence has 10 active tables + 3 migration archive/backup tables** (plus `alembic_version`) and contains several **hard PostgreSQL incompatibilities** that will fail at DDL creation, Alembic migration, or runtime on TiDB Cloud unless refactored.
3. **Most critical blockers identified**:
   - **Dialect-specific column types & defaults**: `postgresql.JSONB` in `models.py` and `8fbf10f0496e`; `server_default="false"` on `User.is_demo` (`Boolean`/`TINYINT(1)`).
   - **64-bit vs 32-bit float precision**: SQLAlchemy `Float` maps to `DOUBLE PRECISION` (64-bit) on PostgreSQL, but maps to single-precision `FLOAT` (32-bit, ~7 decimal digits) on MySQL/TiDB. This will break `scripts/verify_prediction_consistency.py` (`TOLERANCE = 1e-9`) and bulk-vs-single probability checks (`< 1e-12`) unless `Double` / `Float(precision=53)` is used.
   - **Timezone-aware datetimes & sub-second precision**: MySQL/TiDB `DATETIME` stores no timezone offset and defaults to 0 fractional seconds. PyMySQL returns naive `datetime` objects for `DateTime(timezone=True)`, which will raise `TypeError` on UTC comparisons and shift timestamps in `report_service._local()` when the host OS is not UTC.
   - **PostgreSQL-only DML/SQL in services & migrations**: `postgresql.insert(...).on_conflict_do_update(...).returning(...)` (`rate_limit_service.py`), `func.count().filter(...)` (`analytics_service.py`, `outcome_service.py`), `func.timezone(...)` + `func.date_trunc(...)` + `.astext.cast(Float)` + `func.percentile_cont(0.5).within_group(...)` (`analytics_service.py`), `SELECT name FROM pg_timezone_names` (`timezones.py`), `DELETE ... WHERE tuple_().in_(SELECT ... LIMIT ... FOR UPDATE SKIP LOCKED)` (`demo_cleanup_service.py`), `SET TRANSACTION READ ONLY` after SQLAlchemy `autobegin` (`verify_prediction_consistency.py`), and `CAST(... AS jsonb)`, `RETURNING id`, `ON CONFLICT`, `WITH ... INSERT INTO`, `UPDATE ... FROM`, `setval(pg_get_serial_sequence(...))` (`f1a2b3c4d5e6`).
   - **Vercel TLS & packaging**: `backend/certs/` and `backend/.env.mysql` are in `.gitignore`, and `backend/vercel.json` only includes `artifacts/**`. Relying on a gitignored `certs/ca.pem` file will fail TLS verification when Vercel deploys from Git unless handled explicitly.

---

## 1. Current PostgreSQL Architecture

### 1.1 Runtime Stack & Connection Layer
- **Application Entrypoint**: `backend/app/main.py` initializes FastAPI with `lifespan`, verifying the ML artifact SHA-256 (`initialize_model(app, SessionLocal)`) and mounting `PublicSecurityMiddleware` (`app/middleware/rate_limit.py`) plus 12 routers (`auth`, `insights`, `financial`, `prediction`, `bulk_prediction`, `analytics`, `reports`, `system`, `admin`, `disputes`, `internal`, and `disputes.customer_router`).
- **Configuration**: `backend/app/config.py` loads settings via `pydantic-settings` from `backend/.env` with default `DATABASE_URL = "postgresql+psycopg://creditshield:creditshield@localhost:5432/creditshield"`.
- **SQLAlchemy Engine & Sessions**: `backend/app/database.py` creates a single module-level engine:
  ```python
  engine = create_engine(
      get_settings().DATABASE_URL,
      pool_pre_ping=True,
      pool_size=3,
      max_overflow=2,
      future=True,
  )
  ```
  - `SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)`
  - `get_db()` yields one session per request and closes it in `finally`.
  - Background/middleware code (`rate_limit_service.py`, `demo_cleanup_service.py`, `integrity_service.py`) opens short-lived sessions directly via `SessionLocal()` or `SessionLocal.begin()`.

### 1.2 Current Database Schema (Observed in `backend/app/models.py` & `backend/alembic/versions/`)
*(Note: The docstring in `models.py` mentions 5 tables from the original spec, but the schema has evolved to **10 active ORM tables** plus **3 migration backup/archive tables**.)*

| Table | Purpose | Key Columns & Types | Constraints & Indexes |
|---|---|---|---|
| `users` | Public workspace owner (`public-workspace@nextpay.local`), legacy demo rows, and CLI-provisioned `ADMIN` accounts | `id` (PK), `email` (String 255), `full_name` (String 120), `password_hash` (Text), `is_active` (Boolean), `role` (String 10), `is_demo` (Boolean), `last_activity_at` (Timestamptz), `settings` (`JSONB`), `created_at`, `updated_at` | `UNIQUE(email)`, `ck_users_role`, `ix_users_email`, `ix_users_is_demo_last_activity_at` |
| `rate_limits` | Fixed-window IP rate-limit buckets | `bucket_key` (String 128, PK), `window_start` (Timestamptz, PK), `request_count` (Integer), `expires_at` (Timestamptz) | Composite PK `(bucket_key, window_start)`, `ix_rate_limits_expires_at` |
| `model_versions` | Registered ML artifact checksums & verification status | `id` (PK), `model_name`, `model_version`, `artifact_filename`, `artifact_checksum` (String 64), `threshold` (Float), `metadata` (`JSONB`), `created_at`, `sklearn_version`, `last_verified_at`, `last_verification_status` | `UNIQUE(artifact_checksum)` |
| `bulk_uploads` | Bulk CSV upload summaries & error rows | `id` (PK), `user_id` (FK -> `users.id` CASCADE), `file_name`, counts (`Integer`), `processing_status`, `error_rows` (`JSONB`), `processing_ms`, `created_at` | `ix_bulk_uploads_user_id` |
| `predictions` | Stored customer credit risk predictions | `id` (PK), `user_id` (FK -> `users.id` CASCADE), `customer_reference` (String 64), `original_input_data` (`JSONB`), `engineered_features` (`JSONB`), `explanation` (`JSONB`), `default_probability` (Float), `predicted_class` (Integer), `risk_category` (String 10), `threshold_used` (Float), `model_version_id` (FK -> `model_versions.id`), `bulk_upload_id` (FK -> `bulk_uploads.id` CASCADE), `created_at` | `ix_predictions_bulk_upload_id`, `ix_predictions_user_created`, `ix_predictions_user_risk`, `ix_predictions_user_ref` |
| `audit_logs` | Append-only audit events | `id` (PK), `user_id` (FK -> `users.id` SET NULL), `activity_type`, `reference_id`, `entity_type`, `status`, `metadata` (`JSONB`), `created_at` | `ck_audit_logs_status`, `ix_audit_logs_user_id`, `ix_audit_logs_activity_type`, `ix_audit_logs_created_at` |
| `prediction_outcomes` | Manual actual default/paid outcome tracking (1:1 with `predictions`) | `id` (PK), `prediction_id` (FK -> `predictions.id` CASCADE), `outcome` (String 10), `note` (String 200), `updated_by` (FK -> `users.id` SET NULL), `created_at`, `updated_at` | `ck_prediction_outcomes_outcome`, `uq_prediction_outcomes_prediction_id`, `ix_prediction_outcomes_prediction_id` |
| `watchlist_entries` | Shared workspace customer bookmarks | `id` (PK), `user_id` (FK -> `users.id` CASCADE), `customer_reference` (String 64), `created_at` | `uq_watchlist_user_customer`, `ix_watchlist_entries_user_id` |
| `anomaly_reviews` | Review status for rule-based financial anomaly flags | `id` (PK), `user_id` (FK -> `users.id` CASCADE), `prediction_id` (FK -> `predictions.id` CASCADE), `anomaly_key` (String 60), `reviewed_at` | `uq_anomaly_review`, `ix_anomaly_reviews_user_id` |
| `customer_data_disputes` | Credit data disputes & officer review workflow | `id` (PK), `user_id` (FK -> `users.id` CASCADE), `prediction_id` (FK -> `predictions.id` CASCADE), `customer_reference`, `disputed_field`, `original_value` (Float), `reported_value` (Float), `dispute_category`, `description` (Text), `status`, `review_notes` (Text), `verified_value` (Float), `reviewed_by` (FK -> `users.id` SET NULL), `resolved_at`, `created_at`, `updated_at` | `ck_customer_data_disputes_status`, `ck_customer_data_disputes_category`, `ix_customer_data_disputes_user_id`, `ix_customer_data_disputes_pred_id`, `ix_customer_data_disputes_cust_ref`, `ix_customer_data_disputes_status` |
| *Migration tables (`f1a2b3c4d5e6`)* | Reversibility backups for public workspace consolidation | `public_workspace_ownership_backup`, `public_workspace_watchlist_archive`, `public_workspace_anomaly_archive` | FKs to `users.id` (`RESTRICT`), `predictions.id` (`CASCADE`), `uq_pw_ownership_backup` |

---

## 2. All PostgreSQL-Specific Dependencies

### 2.1 Python & System Drivers
| File | Dependency / Usage | Notes |
|---|---|---|
| `backend/requirements.txt:20` | `psycopg[binary]==3.3.9` | PostgreSQL DBAPI driver. `PyMySQL>=1.1` is already present on line 25. Note: PyMySQL may also require `cryptography` if `caching_sha2_password` or `sha256_password` is negotiated, and `certifi` if using a portable CA bundle. |
| `e2e/e2e_workflow.py:6,27,38,81,86` | `import psycopg`, `E2E_DB` (`postgresql://...`) | Direct `psycopg.connect(DB)` with `%s` placeholders for E2E DB verification. |

### 2.2 SQLAlchemy PostgreSQL Dialect Imports
- `backend/app/models.py:13`: `from sqlalchemy.dialects.postgresql import JSONB`
- `backend/app/services/rate_limit_service.py:13`: `from sqlalchemy.dialects.postgresql import insert`
- `backend/alembic/versions/8fbf10f0496e_initial_schema.py:9`: `from sqlalchemy.dialects import postgresql` (`postgresql.JSONB`)

### 2.3 PostgreSQL-Specific Functions, Clauses, and System Catalogs
- **Upsert + Returning**: `backend/app/services/rate_limit_service.py:94-105` uses `postgresql.insert(RateLimit)...on_conflict_do_update(...).returning(RateLimit.request_count)`.
- **Aggregate `FILTER (WHERE ...)`**:
  - `backend/app/services/analytics_service.py:32-34` (`func.count().filter(...)`)
  - `backend/app/services/outcome_service.py:52-57` (`func.count().filter(...)`)
- **Timezone & Truncation**:
  - `backend/app/services/analytics_service.py:55-56`: `func.timezone(tz, Prediction.created_at)` and `func.date_trunc(granularity, local)`
  - `backend/app/utils/timezones.py:42`: `SELECT name FROM pg_timezone_names`
- **JSON Extraction & Ordered-Set Aggregate**:
  - `backend/app/services/analytics_service.py:153-154`: `getattr(Prediction, source)[key].astext.cast(Float)` and `func.percentile_cont(0.5).within_group(v)`
  - `backend/alembic/versions/b7c1e2d4a9f0_enhancements_rbac_audit_integrity.py:45`: `metadata->>'sklearn_version_saved'`
- **Subquery `DELETE` with `LIMIT` + `SKIP LOCKED`**:
  - `backend/app/services/demo_cleanup_service.py:104-120`: `delete(RateLimit).where(tuple_(...).in_(select(...).limit(batch_size).with_for_update(skip_locked=True)))`
- **Read-Only Transaction Statement**:
  - `backend/scripts/verify_prediction_consistency.py:77` & `backend/tests/test_consistency.py:29`: `SET TRANSACTION READ ONLY` after SQLAlchemy `SessionLocal()` autobegin.
- **PostgreSQL Migration & Test DDL/DML**:
  - `backend/alembic/versions/f1a2b3c4d5e6_public_shared_workspace.py`: `CAST(:settings AS jsonb)`, `RETURNING id`, `ON CONFLICT ... DO NOTHING`, `WITH ... INSERT INTO`, `UPDATE ... FROM`, `setval(pg_get_serial_sequence(...))`.
  - `backend/tests/conftest.py`: `DROP TABLE IF EXISTS ... CASCADE`, `TRUNCATE ... RESTART IDENTITY CASCADE`, Neon hostname guard, `creditshield_test` PG URL.
  - `backend/tests/test_migration_reversibility.py`: `'...'::jsonb`, `RETURNING id`, `pg_tables`, `true` boolean literals.
  - `backend/tests/test_database.py:14`: asserts `cols["original_input_data"] == "JSONB"`.

### 2.4 Local Infrastructure & Labels
- `docker-compose.yml`: `postgres:16`, `pg_isready`, `pgdata`, `postgresql+psycopg://...`
- `backend/.env.example:2` & `backend/app/config.py:16`: default `postgresql+psycopg://...` `DATABASE_URL`
- `backend/app/services/health_service.py:33,39`: `"Cannot connect to PostgreSQL."`, `"PostgreSQL is reachable."`
- `backend/app/routes/system.py:259`: `"served through FastAPI, PostgreSQL and React."`
- `frontend/src/components/HealthPanel.jsx:44`: `["PostgreSQL", comp("database")]` *(Frontend UI label — see Requirement 1 / Section 8 before altering)*

---

## 3. Files That Require Modifications

### 3.1 Core Backend & Dependencies (Must Modify)
| File | Required Changes |
|---|---|
| `backend/requirements.txt` | Remove/replace `psycopg[binary]==3.3.9` (or keep only if dual-dialect testing is desired during cutover), pin `PyMySQL>=1.1` (e.g., `PyMySQL==1.1.x`), add `cryptography` (for PyMySQL secure auth plugins if needed) and `certifi` (if using Mozilla root CAs for TLS). |
| `backend/app/config.py` | Update default `DATABASE_URL` format/example; add optional TiDB TLS/pool settings (`DB_SSL_CA: str | None = None`, `DB_SSL_CA_PEM: str | None = None`, `DB_POOL_RECYCLE: int = 300`, `DB_CONNECT_TIMEOUT: int = 10`). |
| `backend/app/database.py` | Configure PyMySQL TLS `connect_args` (supporting file path or PEM env var via `ssl.SSLContext`) when URL starts with `mysql`, add `pool_recycle=300` (and `connect_timeout`), keep `pool_pre_ping=True`, `pool_size=3`, `max_overflow=2`. |
| `backend/app/models.py` | Replace `JSONB` with `JSON` (or `JSONB` variant); introduce `UTCDateTime` `TypeDecorator` (`DATETIME(6)` on MySQL/TiDB returning timezone-aware UTC); upgrade `Float` -> `Double` / `Float(precision=53)` on `default_probability`, `threshold_used`, `ModelVersion.threshold`, and dispute value columns; change `User.is_demo` `server_default="false"` -> `server_default=sa.false()`. |
| `backend/app/services/rate_limit_service.py` | Replace `postgresql.insert` + `.on_conflict_do_update(...).returning(...)` with MySQL/TiDB `sqlalchemy.dialects.mysql.insert` + `.on_duplicate_key_update(...)` followed by atomic read/return of `request_count`. |
| `backend/app/services/analytics_service.py` | Replace `func.count().filter(...)` with `CASE` expressions; replace `func.timezone` + `func.date_trunc` in `trends()`; replace `.astext.cast(Float)` + `percentile_cont(0.5)` in `input_statistics()`. |
| `backend/app/services/outcome_service.py` | Replace `func.count().filter(...)` in `summary()` with `func.sum(case((..., 1), else_=0))`. |
| `backend/app/utils/timezones.py` | Remove `SELECT name FROM pg_timezone_names`; validate zones cleanly via Python `zoneinfo.available_timezones()` (plus `LEGACY_ALIASES`). |
| `backend/app/services/demo_cleanup_service.py` | Fix `DELETE FROM rate_limits WHERE (bucket_key, window_start) IN (SELECT ... LIMIT ...)` (MySQL Errors 1093 & 1235) by fetching target keys first or using `DELETE ... ORDER BY ... LIMIT`. |
| `backend/app/services/report_service.py` | Defensively ensure `dt` in `_local(dt, tz)` treats naive datetimes as `timezone.utc` before `.astimezone(ZoneInfo(tz))` (belt-and-suspenders alongside `UTCDateTime`). |
| `backend/app/services/health_service.py` | Update `"Cannot connect to PostgreSQL."` / `"PostgreSQL is reachable."` messages (e.g., to `"Database"` or `"TiDB (MySQL)"`) and ensure `check_database()` handles MySQL/TiDB connection errors cleanly. |
| `backend/app/routes/system.py` | Optionally update `about` text on line 259 (`"PostgreSQL"` -> `"TiDB (MySQL)"` or `"MySQL"`), while preserving JSON schema keys. |

### 3.2 Alembic Migrations (Must Modify if Running Migrations Against TiDB)
| File | Required Changes |
|---|---|
| `backend/alembic/env.py` | Pass the same TLS `connect_args` (or reuse `app.database.engine` / helper) in `run_migrations_online()` so `alembic` CLI connects over TLS to TiDB Cloud. |
| `backend/alembic/versions/8fbf10f0496e_initial_schema.py` | Replace `postgresql.JSONB(astext_type=sa.Text())` with `sa.JSON()` (or variant) and use `DATETIME(6)`-compatible `DateTime` / `Double` types. |
| `backend/alembic/versions/b7c1e2d4a9f0_enhancements_rbac_audit_integrity.py` | Replace `metadata->>'sklearn_version_saved'` with dialect-aware `JSON_UNQUOTE(JSON_EXTRACT(metadata, '$.sklearn_version_saved'))` for MySQL/TiDB; guard `drop_constraint(..., type_="check")` for MySQL/TiDB compatibility. |
| `backend/alembic/versions/f1a2b3c4d5e6_public_shared_workspace.py` | Branch or rewrite PostgreSQL-only SQL (`CAST(:settings AS jsonb)`, `RETURNING id`, `ON CONFLICT ... DO NOTHING`, `WITH ... INSERT INTO`, `UPDATE ... FROM`, `setval(pg_get_serial_sequence(...))`) to MySQL/TiDB equivalents. |
| `backend/alembic/versions/c3d5f7a9b1e2_*.py`, `d5e7a9c1b3f4_*.py`, `e6f8a0b2c4d6_*.py`, `f7a9b1c3d5e7_*.py` | Ensure `DateTime(timezone=True)` aligns with `DATETIME(6)` on MySQL/TiDB if microsecond precision is expected from migrations; verify `server_default=sa.func.now()`. |

### 3.3 Scripts, Deployment, Environment, & Tests
| File | Required Changes |
|---|---|
| `backend/scripts/verify_prediction_consistency.py` | Replace `db.execute(text("SET TRANSACTION READ ONLY"))` with `SET SESSION TRANSACTION READ ONLY` before transaction start (or read-only engine `execution_options` / raw cursor before `BEGIN`) so MySQL/TiDB does not raise Error 1568. |
| `backend/vercel.json` | Ensure CA certificate handling does not rely on excluded/gitignored files; if `certs/ca.pem` is committed, add `"certs/**"` to `includeFiles` (note: breaks existing `test_vercel_packaging_and_artifact_configuration` assertion unless updated, or use `certifi` / `DB_SSL_CA_PEM` env var so `vercel.json` stays `includeFiles: "artifacts/**"`). |
| `backend/.env.example` & `docker-compose.yml` | Update `DATABASE_URL` example to `mysql+pymysql://...`; optionally update `docker-compose.yml` to TiDB/MySQL 8.0 for local development. |
| `backend/tests/conftest.py` | Update `TEST_DATABASE_URL` guard/default for MySQL/TiDB test DB (keeping Neon & non-`_test` safety guards!), replace `DROP ... CASCADE` and `TRUNCATE ... RESTART IDENTITY CASCADE` with `SET FOREIGN_KEY_CHECKS = 0` + per-table `DROP` / `TRUNCATE`. |
| `backend/tests/test_database.py` | Update assertion `cols["original_input_data"] == "JSONB"` to accept `"JSON"` (or `"JSONB"`/`"JSON"`). |
| `backend/tests/test_health.py` | Line 33: add `"mysql+" not in text`; line 47: use a MySQL/PyMySQL unreachable URL with `connect_args={"connect_timeout": 1}` instead of `postgresql+psycopg://...?connect_timeout=1`. |
| `backend/tests/test_migration_reversibility.py` | Replace `'...'::jsonb`, `RETURNING id`, `pg_tables`, `true` literals, and `ws_row[0] is False` (MySQL raw SQL returns `0`) with dialect-safe/MySQL queries. |
| `backend/tests/test_consistency.py` | Update `SET TRANSACTION READ ONLY` setup and `pytest.raises(Exception, match=...)` to match MySQL/TiDB read-only error text. |
| `backend/tests/test_rate_limit_and_cleanup.py` | Update `validate_test_database_url` test cases (and add TiDB Cloud hostname rejection guard!) + thread-pool engine `connect_args` if testing against TLS TiDB. |
| `e2e/e2e_workflow.py` | Switch `psycopg` -> `pymysql` / SQLAlchemy, `%s` parameter handling, and DB URL format. |

### 3.4 Explicitly Preserved (No Changes Needed)
- **ML Core**: `backend/app/ml/credit_default_preprocessing.py`, `backend/app/ml/feature_engineering.py`, `backend/app/ml/model_loader.py`, `backend/artifacts/*`, `backend/original_ml_files/*`.
- **Pydantic Schemas & Validation**: `backend/app/schemas.py`, `backend/app/utils/csv_validation.py`.
- **Pure Business Logic Services**: `anomaly_service.py`, `csv_preview_service.py`, `financial_config.py`, `financial_service.py`, `profiling_service.py`, `repayment_service.py`, `risk_summary_report.py`, `suggestion_service.py`, `admin_service.py`, `audit_service.py` *(uses `.ilike()` — verify collation only)*, `bulk_prediction.py`, `dispute_service.py` *(uses `.ilike()` — verify collation only)*, `integrity_service.py`, `prediction_service.py`, `watchlist_service.py`.
- **Frontend**: All files in `frontend/` preserved as-is per Requirement 1 (`HealthPanel.jsx:44` displays the static label `"PostgreSQL"` for `comp("database")`; see Section 8).

---

## 4. MySQL / TiDB Compatibility Issues (Detailed Analysis)

### 4.1 `JSONB` vs `JSON` (`models.py`, `8fbf10f0496e`, `analytics_service.py`)
- **Issue**: `sqlalchemy.dialects.postgresql.JSONB` raises `CompileError` when compiling DDL for the `mysql+pymysql` dialect.
- **Affected columns**: `users.settings`, `model_versions.metadata`, `bulk_uploads.error_rows`, `predictions.original_input_data`, `predictions.engineered_features`, `predictions.explanation`, `audit_logs.metadata`.
- **TiDB behavior**: TiDB supports native MySQL `JSON` columns (binary JSON storage). None of these 7 columns are indexed or in constraints, so switching to `sa.JSON()` works cleanly.
- **JSON path extraction**: `analytics_service.input_statistics()` uses `Prediction.original_input_data[key].astext.cast(Float)` (`JSONB ->> key`). In MySQL/TiDB, `JSON_EXTRACT(col, '$.KEY')` returns a JSON value (`CAST(JSON_UNQUOTE(JSON_EXTRACT(col, '$.KEY')) AS DOUBLE)` or `col->'$.KEY'` / `col->>'$.KEY'`). Note that in TiDB, `JSON` `null` (e.g., `PAY_TO_BILL_RATIO: null` in `engineered_features`) unquoted with `JSON_UNQUOTE` can return the string `'null'` if not guarded with `NULLIF(..., 'null')` or `JSON_TYPE(...) != 'NULL'`! Using `CASE WHEN JSON_TYPE(JSON_EXTRACT(col, '$.KEY')) IN ('INTEGER','DOUBLE','DECIMAL') THEN CAST(JSON_UNQUOTE(JSON_EXTRACT(col, '$.KEY')) AS DOUBLE) END` (or computing stats in Python over scoped rows, like `financial_behaviour()` already does) avoids string `'null'` cast errors completely.

### 4.2 Floating-Point Precision (`Float` vs `DOUBLE` / `Double`)
- **Issue**: In PostgreSQL, `sa.Float()` creates `DOUBLE PRECISION` (64-bit IEEE 754). In MySQL/TiDB, `sa.Float()` creates **`FLOAT`** (32-bit IEEE 754, ~7 digits precision).
- **Impact**: `Prediction.default_probability` (compared at `TOLERANCE = 1e-9` in `scripts/verify_prediction_consistency.py` and `1e-12` in `tests/test_bulk_prediction.py:41`, `tests/test_bulk_detailed.py:114`), `threshold_used`, `ModelVersion.threshold`, and `CustomerDataDispute` monetary values (`original_value`, `reported_value`, `verified_value`) will lose precision on storage.
- **Fix**: Use `sa.Double()` (or `sa.Float(precision=53)`) which compiles to `DOUBLE` on MySQL/TiDB and `DOUBLE PRECISION` on PostgreSQL.

### 4.3 `DateTime(timezone=True)`, UTC Semantics, & Fractional Seconds
- **Issue 1 (Naive datetimes from PyMySQL)**: MySQL/TiDB `DATETIME` does not store timezones (`TIMESTAMP` has a 2038 limit and implicit session-TZ conversion, so `DATETIME` is strongly preferred in TiDB). PyMySQL returns **naive** `datetime` objects even when the SQLAlchemy column is declared `DateTime(timezone=True)`.
  - `report_service.py:141`: `dt.astimezone(ZoneInfo(tz))` interprets a naive `datetime` as the **host OS local timezone**, NOT UTC — silently shifting timestamps on any non-UTC host (e.g., Windows dev machines in `Asia/Kolkata`).
  - `rate_limit_service.py`, `demo_cleanup_service.py`, and tests compare DB timestamps against `datetime.now(timezone.utc)`, which raises `TypeError: can't compare offset-naive and offset-aware datetimes`.
- **Issue 2 (Microsecond truncation)**: MySQL/TiDB `DATETIME` defaults to `fsp=0` (whole seconds), truncating microseconds on `created_at` / `updated_at` / `last_verified_at`.
- **Fix**: Define a `UTCDateTime` `TypeDecorator` wrapping `DateTime(timezone=True)` with `.with_variant(mysql.DATETIME(fsp=6), "mysql")` that normalizes bound values to naive UTC and attaches `tzinfo=timezone.utc` on read.
- **Issue 3 (`onupdate=func.now()` & `server_default`)**: `User.updated_at`, `PredictionOutcome.updated_at`, and `CustomerDataDispute.updated_at` use `server_default=func.now(), onupdate=func.now()`. In MySQL/TiDB, `DATETIME(6)` columns with `DEFAULT CURRENT_TIMESTAMP(6)` require matching precision: `func.now()` emits `now()` / `CURRENT_TIMESTAMP` which can fail or mismatch `DATETIME(6)` unless `CURRENT_TIMESTAMP(6)` is used on DDL (`sa.text("CURRENT_TIMESTAMP(6)")` in MySQL dialect)!

### 4.4 `Boolean` `server_default="false"` (`User.is_demo`)
- **Issue**: `backend/app/models.py:35` declares `is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)`.
- **TiDB Error**: MySQL/TiDB maps `Boolean` to `TINYINT(1)` and rejects `DEFAULT 'false'` with `ERROR 1067 (42000): Invalid default value for 'is_demo'`.
- **Fix**: Use `server_default=sa.false()` (already used in `f7a9b1c3d5e7_visitor_security.py:19`), which SQLAlchemy compiles to `false` on PostgreSQL and `0` on MySQL/TiDB.

### 4.5 UUID Columns
- **Audit result**: Confirmed **0 UUID columns** exist in `models.py` or any Alembic migration. All primary keys are `Integer` (`AUTO_INCREMENT`), and `customer_reference` is `String(64)` (`CS-YYYYMMDD-XXXXXX`). No UUID compatibility changes needed.

### 4.6 Rate Limiting Upsert (`rate_limit_service.py`)
- **Issue**: `rate_limit_service.py:94-111` uses PostgreSQL `INSERT ... ON CONFLICT (bucket_key, window_start) DO UPDATE SET request_count = rate_limits.request_count + 1 ... RETURNING rate_limits.request_count`.
- **TiDB behavior**: TiDB/MySQL does not support `ON CONFLICT` or `INSERT ... RETURNING`.
- **Fix**: Use `sqlalchemy.dialects.mysql.insert(RateLimit).on_duplicate_key_update(request_count=RateLimit.request_count + 1, expires_at=end + timedelta(days=2))`, followed inside the same transaction/session by `SELECT request_count FROM rate_limits WHERE bucket_key = :b AND window_start = :w` (and `commit()`). Because TiDB executes `INSERT ... ON DUPLICATE KEY UPDATE` atomically at the row level and the subsequent `SELECT` in the same transaction reads the updated row, concurrency across multiple Vercel serverless instances remains atomic and exact. *(Note: ensure `RateLimit.window_start` uses the same `DATETIME(6)` / `UTCDateTime` precision on insert and `WHERE` lookup.)*

### 4.7 Aggregate `FILTER (WHERE ...)` (`analytics_service.py`, `outcome_service.py`)
- **Issue**: `func.count().filter(...)` generates `COUNT(*) FILTER (WHERE ...)`, which is invalid syntax in MySQL and TiDB (`ERROR 1064`).
- **Locations**:
  - `analytics_service.py:32-34` (`summary`)
  - `outcome_service.py:52-57` (`summary`)
- **Fix**: Replace with standard SQL `CASE`:
  ```python
  func.coalesce(func.sum(case((Prediction.risk_category == "Low", 1), else_=0)), 0)
  ```
  *(Note: `int(...)` coercion in `analytics_service.py` / `outcome_service.py` is important because MySQL `SUM()` returns `DECIMAL`, which PyMySQL maps to `decimal.Decimal` rather than `int`!)*

### 4.8 Timezone Conversion, `date_trunc`, & `percentile_cont` (`analytics_service.py`, `timezones.py`)
- **Issue 1 (`timezones.py:42`)**: `SELECT name FROM pg_timezone_names` fails on MySQL/TiDB (`Table 'pg_timezone_names' doesn't exist`). Though swallowed by `try/except`, it wastes a DB round-trip on every `resolve_tz()` call because `_DB_ZONES` stays `None`.
  - **Fix**: Validate against Python `zoneinfo.available_timezones()` (with `LEGACY_ALIASES` already mapping legacy Chrome names like `Asia/Calcutta` -> `Asia/Kolkata`).
- **Issue 2 (`analytics_service.py:55-56`)**: `func.timezone(tz, Prediction.created_at)` and `func.date_trunc(granularity, local)` do not exist in MySQL/TiDB.
  - **Options**:
    - *Option A (Python aggregation — recommended for consistency)*: Query `(Prediction.created_at, Prediction.predicted_class, Prediction.default_probability)` via `scoped(...)` and group by local `ZoneInfo(tz)` day / ISO Monday-start week (`d - timedelta(days=d.weekday())`) / month (`d.replace(day=1)`) in Python, matching `probability_histogram()` and `financial_behaviour()` in the same file. This avoids any MySQL/TiDB timezone table differences (e.g., DST rules or legacy aliases).
    - *Option B (SQL in TiDB)*: Use `CONVERT_TZ(created_at, '+00:00', tz)` + `DATE(local)` / `DATE_SUB(DATE(local), INTERVAL WEEKDAY(local) DAY)` / `DATE_FORMAT(local, '%Y-%m-01')`, verified against TiDB's Go tzdata for all `zoneinfo` names.
- **Issue 3 (`analytics_service.py:153-154`)**: `func.percentile_cont(0.5).within_group(v)` does not exist in MySQL/TiDB.
  - **Fix**: Either fetch the scoped `original_input_data` & `engineered_features` JSON columns (or extracted numeric columns) and compute `count`, `mean`, `median` (`np.median`), `min`, `max` in Python, or compute median via TiDB window functions (`ROW_NUMBER()` + `COUNT()`) in SQL. Given `financial_behaviour()` already fetches `(original_input_data, engineered_features, predicted_class)` for the same `scoped()` range, Python-side computation (or single-pass SQL `COUNT/AVG/MIN/MAX` + Python median if needed) is clean and guaranteed identical to PostgreSQL `percentile_cont(0.5)`.

### 4.9 Cleanup `DELETE` with Subquery `LIMIT` & `FOR UPDATE SKIP LOCKED` (`demo_cleanup_service.py`)
- **Issue**: Lines 104-120 execute:
  ```python
  expired = select(RateLimit.bucket_key, RateLimit.window_start).where(...).limit(batch_size).with_for_update(skip_locked=True)
  db.execute(delete(RateLimit).where(tuple_(RateLimit.bucket_key, RateLimit.window_start).in_(expired)))
  ```
  In MySQL/TiDB, deleting from `rate_limits` with an `IN (SELECT ... FROM rate_limits ... LIMIT ...)` subquery fails with **Error 1093** (*target table specified in FROM clause*) and **Error 1235** (*LIMIT in IN subquery not supported*).
- **Fix**: Materialize the bounded list of `(bucket_key, window_start)` tuples in Python (`rows = db.execute(select(...).limit(batch_size)).all()`), then execute `DELETE FROM rate_limits WHERE (bucket_key, window_start) IN (...)` with literal bound values (or `DELETE FROM rate_limits WHERE expires_at < :now ORDER BY expires_at LIMIT :batch_size` which TiDB/MySQL supports natively).
- Also check lines 63 & 75 (`.with_for_update(skip_locked=True)` on `users`): TiDB v6.3+ supports `SKIP LOCKED` in pessimistic mode; test explicitly on the target TiDB Cloud Serverless cluster (or use standard `with_for_update()` since cron runs sequentially).

### 4.10 Case-Sensitivity, Collations, & `DECIMAL` Return Types
- **`.ilike()`**: Used in `dispute_service.py`, `audit_service.py`, `prediction.py`, `admin.py`. SQLAlchemy's MySQL dialect compiles `.ilike()` to `lower(col) LIKE lower(:param)`, which works identically across `utf8mb4_bin` and `utf8mb4_0900_ai_ci`.
- **String equality (`customer_reference`, `email`)**: PostgreSQL defaults to case-sensitive equality (`'CUST-1' != 'cust-1'`). Ensure TiDB tables use **`utf8mb4_bin`** (or explicitly verify collation on TiDB Cloud, where `utf8mb4_bin` is common on older clusters and `utf8mb4_0900_ai_ci` on newer MySQL-8-compatible clusters) so `customer_reference` lookups remain case-consistent with PostgreSQL.
- **`SUM()` returning `Decimal`**: In MySQL/TiDB, `func.sum(Prediction.predicted_class)` returns `decimal.Decimal`. Existing code in `analytics_service.py` already wraps `int(defaults)` / `int(df)`, which handles `Decimal`, but `outcome_service.py` `tp, fp, fn, tn` from `SUM(CASE ...)` should also be wrapped with `int(...)` so FastAPI JSON serialization returns `int` rather than `Decimal` (or string).
- **`CheckConstraint` enforcement in TiDB**: TiDB parses `CHECK (...)` constraints, and enforcement depends on `tidb_enable_check_constraint` (often `OFF` by default in some TiDB versions). Application-level Pydantic validation (`CustomerInput`, `DisputeCreate`, `DisputeUpdate`, `OutcomeUpdate`) and `admin_service.py` enforce all valid values, so runtime API contracts are unaffected.
- **`SET TRANSACTION READ ONLY` (`verify_prediction_consistency.py`)**: SQLAlchemy 2.0 `SessionLocal()` opens an implicit transaction (`BEGIN`) on the first `db.execute(...)`. Running `SET TRANSACTION READ ONLY` inside an active transaction raises MySQL/TiDB **Error 1568** (*Transaction characteristics can't be changed while a transaction is in progress*). Use `SET SESSION TRANSACTION READ ONLY` (or raw DBAPI / connection `AUTOCOMMIT` before `BEGIN`) and reset on close.

---

## 5. Proposed SQLAlchemy Model Changes (`backend/app/models.py`)

*Do not implement yet; target design for review:*

1. **Dialect-Agnostic JSON Type**:
   - Replace `from sqlalchemy.dialects.postgresql import JSONB` with `from sqlalchemy import JSON` (or `JSON().with_variant(JSONB(), "postgresql")` if dual-DB support is kept during cutover).
   - Applies to: `User.settings`, `ModelVersion.meta`, `BulkUpload.error_rows`, `Prediction.original_input_data`, `Prediction.engineered_features`, `Prediction.explanation`, `AuditLog.meta`.
2. **64-bit Floating-Point Precision (`Double`)**:
   - Import `Double` from `sqlalchemy` (SQLAlchemy 2.1.9 supports `Double`, compiling to `DOUBLE` on MySQL/TiDB and `DOUBLE PRECISION` on PostgreSQL).
   - Update:
     - `ModelVersion.threshold`: `Mapped[float] = mapped_column(Double, nullable=False)`
     - `Prediction.default_probability`: `Mapped[float] = mapped_column(Double, nullable=False)`
     - `Prediction.threshold_used`: `Mapped[float] = mapped_column(Double, nullable=False)`
     - `CustomerDataDispute.original_value`, `reported_value`, `verified_value`: `Double`
3. **Timezone-Safe UTC Datetime (`UTCDateTime` `TypeDecorator`)**:
   - Implement a `UTCDateTime(TypeDecorator)`:
     ```python
     class UTCDateTime(TypeDecorator):
         impl = DateTime(timezone=True)
         cache_ok = True

         def load_dialect_impl(self, dialect):
             if dialect.name == "mysql":
                 return dialect.type_descriptor(mysql.DATETIME(fsp=6))
             return dialect.type_descriptor(DateTime(timezone=True))

         def process_bind_param(self, value, dialect):
             if value is not None and dialect.name == "mysql":
                 if value.tzinfo is not None:
                     return value.astimezone(timezone.utc).replace(tzinfo=None)
             return value

         def process_result_value(self, value, dialect):
             if value is not None and value.tzinfo is None:
                 return value.replace(tzinfo=timezone.utc)
             return value
     ```
   - Apply `UTCDateTime` to all 15 timestamp columns across `User`, `RateLimit`, `ModelVersion`, `BulkUpload`, `Prediction`, `AuditLog`, `PredictionOutcome`, `WatchlistEntry`, `AnomalyReview`, and `CustomerDataDispute`.
   - Ensure `server_default` matches `fsp=6` on MySQL/TiDB (e.g., `func.current_timestamp(6)` on MySQL vs `func.now()` on PostgreSQL, or a helper `_now_default()`).
4. **Boolean `server_default`**:
   - Change `User.is_demo` line 35 from `server_default="false"` to `server_default=sa.false()`.
5. **Index & Key Length Verification**:
   - `RateLimit` composite PK `(String(128), DATETIME(6))` = ~520 bytes in `utf8mb4` (well under TiDB's 3072-byte index key limit).
   - `User.email` (`String(255)` unique index) = ~1020 bytes in `utf8mb4` (safe).
   - All composite indexes (`ix_predictions_user_created`, `ix_predictions_user_risk`, `ix_predictions_user_ref`, `ix_users_is_demo_last_activity_at`) are well within limits.

---

## 6. Proposed Alembic Migration Strategy

### 6.1 Current Revision Chain
1. `8fbf10f0496e` — Initial 5 tables (`model_versions`, `users`, `audit_logs`, `bulk_uploads`, `predictions`) — uses `postgresql.JSONB`
2. `b7c1e2d4a9f0` — RBAC roles, audit entity/status, model verification, bulk duration — uses `metadata->>'sklearn_version_saved'` and `drop_constraint(..., type_="check")`
3. `c3d5f7a9b1e2` — `prediction_outcomes`
4. `d5e7a9c1b3f4` — `watchlist_entries` and `anomaly_reviews`
5. `e6f8a0b2c4d6` — `customer_data_disputes`
6. `f7a9b1c3d5e7` — `users.is_demo`, `users.last_activity_at`, `rate_limits`
7. `f1a2b3c4d5e6` *(HEAD)* — Public shared workspace consolidation + 3 backup/archive tables — uses `CAST(:settings AS jsonb)`, `RETURNING id`, `ON CONFLICT`, `WITH ... INSERT INTO`, `UPDATE ... FROM`, `setval(pg_get_serial_sequence(...))`

### 6.2 Recommended Strategy: Make Existing Revisions Dialect-Aware (`postgresql` + `mysql`)
Rather than discarding history or relying solely on `create_all`, updating `alembic/env.py` and the 3 PostgreSQL-specific revisions (`8fbf10f0496e`, `b7c1e2d4a9f0`, `f1a2b3c4d5e6`) so the **exact same single linear head (`f1a2b3c4d5e6`)** runs cleanly on both TiDB Cloud and PostgreSQL gives the cleanest auditability and preserves `test_migration_reversibility.py`:
1. **`alembic/env.py`**: Reuse engine configuration (including TLS `connect_args` for `mysql+pymysql://`).
2. **`8fbf10f0496e`**: Replace `postgresql.JSONB(...)` with `sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")`, `sa.Float()` -> `sa.Double()`, `DateTime(timezone=True)` -> `UTCDateTime` / `mysql.DATETIME(fsp=6)` variant, and `server_default` timestamp precision compatible with `DATETIME(6)`.
3. **`b7c1e2d4a9f0`**:
   - Check `op.get_bind().dialect.name`: on `"mysql"`, execute `UPDATE model_versions SET sklearn_version = JSON_UNQUOTE(JSON_EXTRACT(metadata, '$.sklearn_version_saved'))`.
   - In `downgrade()`, guard `drop_constraint(..., type_="check")` for MySQL/TiDB (or verify constraint existence via `inspector.get_check_constraints()`).
4. **`f1a2b3c4d5e6`**:
   - Branch on `conn.dialect.name == "mysql"`:
     - Insert workspace user without `CAST(... AS jsonb)` or `RETURNING id`; retrieve `ws_id` via `res.lastrowid` or subsequent `SELECT id FROM users WHERE email = :email`.
     - Replace `WITH ... INSERT INTO ... ON CONFLICT DO NOTHING` with `INSERT IGNORE INTO ... WITH ... SELECT ...` (or `INSERT IGNORE INTO ... SELECT ... FROM (SELECT ... ROW_NUMBER()/FIRST_VALUE() ...) AS ranked` — note MySQL/TiDB requires `WITH` *after* `INSERT INTO` or as a derived table in `SELECT`, not before `INSERT`!).
     - Replace `UPDATE {table} AS t SET {col} = b.original_user_id FROM ...` in `downgrade()` with `UPDATE {table} AS t JOIN public_workspace_ownership_backup AS b ON t.id = b.record_id SET t.{col} = b.original_user_id WHERE b.table_name = :table_name AND b.column_name = :col_name`.
     - Replace `setval(pg_get_serial_sequence(...))` in `downgrade()` with `ALTER TABLE {tbl} AUTO_INCREMENT = {max_id + 1}` (explicit `id` inserts in MySQL/TiDB also auto-advance `AUTO_INCREMENT`, and resetting explicitly ensures safety).
5. **New Additive Migration (post-cutover if needed)**: If an existing schema was created via an earlier revision, add a final verification/no-op or precision alignment revision; otherwise `alembic upgrade head` on the fresh TiDB database produces the exact target schema at `f1a2b3c4d5e6`.

*Note on Data Import vs `f1a2b3c4d5e6`*: When bootstrapping an empty TiDB database via `alembic upgrade head`, `f1a2b3c4d5e6` automatically inserts `public-workspace@nextpay.local` (likely `id=1`). During data migration from Neon PostgreSQL (which already contains `public-workspace@nextpay.local` and all historical IDs), either truncate/clear the auto-created `users` row before importing Neon rows with their exact original IDs, or upsert/skip cleanly so `id` relationships remain 100% identical.

---

## 7. Data Migration & Verification Strategy (Neon PostgreSQL -> TiDB Cloud)

To satisfy **Requirement 5** (preserve all customer records, IDs, relationships, timestamps, audit history, and existing data) and **Requirement 7** (read-only on Neon):

### 7.1 Pre-Migration Preparation
1. **Freeze writes** (brief maintenance window) on the production backend or take a consistent Neon snapshot/read-only export so no rows change mid-copy.
2. **Create fresh schema on TiDB Cloud** using the updated `alembic upgrade head` (at `f1a2b3c4d5e6`).
3. **Clear bootstrap workspace user on TiDB** (if `f1a2b3c4d5e6` inserted `public-workspace@nextpay.local` on an empty DB) so Neon's exact `users.id` values are imported without `email` unique key conflict.

### 7.2 Ordered Table Export & Import (FK Dependency Order)
Export from Neon in read-only mode (`SET TRANSACTION READ ONLY`) and load into TiDB Cloud in strict parent-before-child order (preserving exact primary key `id`s and UTC timestamps to 6 fractional digits):
1. `users`
2. `model_versions`
3. `bulk_uploads`
4. `predictions`
5. `prediction_outcomes`
6. `watchlist_entries`
7. `anomaly_reviews`
8. `customer_data_disputes`
9. `audit_logs`
10. `rate_limits`
11. Migration archive tables (if present in Neon): `public_workspace_ownership_backup`, `public_workspace_watchlist_archive`, `public_workspace_anomaly_archive`

*Implementation notes for the migration script*:
- Serialize `JSONB` columns cleanly as JSON strings (`json.dumps(..., ensure_ascii=False)`).
- Normalize all `timestamptz` values to UTC `%Y-%m-%d %H:%M:%S.%f` (`DATETIME(6)`).
- After importing each auto-increment table, verify/set `ALTER TABLE <tbl> AUTO_INCREMENT = <MAX(id) + 1>` (TiDB allows `AUTO_INCREMENT` bumping; note TiDB `AUTO_ID_CACHE` behavior if contiguous IDs are desired).

### 7.3 Post-Migration Verification Checklist
1. **Row count parity**: Compare `COUNT(*)` for all 10 active tables + 3 archive tables between Neon and TiDB.
2. **Primary key & FK integrity**: Compare `MIN(id)`, `MAX(id)`, and verify zero orphaned foreign keys across `predictions`, `bulk_uploads`, `prediction_outcomes`, `watchlist_entries`, `anomaly_reviews`, `customer_data_disputes`, and `audit_logs`.
3. **JSON & Float fidelity**: Spot-check and hash-compare `original_input_data`, `engineered_features`, `explanation`, `error_rows`, `users.settings`, `model_versions.metadata`, and `default_probability` (`abs(pg - tidb) < 1e-12`).
4. **ML consistency gate**: Run `python scripts/verify_prediction_consistency.py` against TiDB Cloud — must report **0 discrepancies** (`TOLERANCE = 1e-9`) across every stored prediction!
5. **Timestamp & timezone parity**: Compare `analytics/trends`, `analytics/summary`, and `reports/customer/{id}` PDF output for a known IST-boundary record between Neon and TiDB.

---

## 8. Potential Risks & Backward-Compatibility Concerns

1. **Vercel TLS Certificate Availability (High Risk)**:
   - `.gitignore` excludes `backend/certs/` and `backend/.env.mysql`, and `backend/vercel.json` only has `includeFiles: "artifacts/**"`.
   - If `database.py` hardcodes `certs/ca.pem` (as `test_tidb_connection.py` does), Vercel deployment from Git will crash with `FileNotFoundError` or fail SSL handshake.
   - **Mitigation**: Support `DB_SSL_CA_PEM` env var (loaded via `ssl.create_default_context(cadata=...)`), fallback to `certifi.where()` / `/etc/ssl/certs/ca-certificates.crt` (ISRG Root X1 / DigiCert used by TiDB Cloud), or commit `certs/ca.pem` and include it in `vercel.json`.
2. **Vercel Serverless Connection Limits & Idle Drops (Medium Risk)**:
   - TiDB Cloud closes idle connections after a timeout; `pool_recycle=300` + `pool_pre_ping=True` is mandatory in `backend/app/database.py`.
   - Under concurrent Vercel lambdas, monitor total active connections vs TiDB Cloud tier limits (`pool_size=3, max_overflow=2` is already conservative).
3. **32-bit `FLOAT` Precision Loss if `Double` is Missed (High Risk)**:
   - Leaving `sa.Float()` in `models.py` / `8fbf10f0496e` silently creates 32-bit `FLOAT` in TiDB, breaking `verify_prediction_consistency.py` and `test_bulk_prediction.py`.
4. **Silent Timezone Shifting on Non-UTC Hosts (High Risk)**:
   - Without `UTCDateTime`, PyMySQL returns naive datetimes and `report_service._local()` will misinterpret UTC timestamps as server-local time.
5. **TiDB Collation Differences (`utf8mb4_bin` vs `utf8mb4_0900_ai_ci`) (Medium Risk)**:
   - If TiDB Cloud uses a case-insensitive collation (`_ci`), `customer_reference` equality (`CUST-1` vs `cust-1`) and `uq_watchlist_user_customer` behave case-insensitively unlike PostgreSQL. Explicitly specify `utf8mb4_bin` (or `COLLATE utf8mb4_bin` on `customer_reference` / `email` if strict PostgreSQL parity is required — note `auth.py` and `admin_service.py` already `.lower()` emails).
6. **TiDB `AUTO_ID_CACHE` Non-Contiguous IDs (Low Risk)**:
   - TiDB Serverless may allocate non-contiguous `AUTO_INCREMENT` IDs (jumping by e.g. 1000 or 30000 across restarts/nodes) unless `AUTO_ID_CACHE = 1` is set in table options. Functional behavior is unaffected (`DSP-0001` / `BU-00001` still format cleanly), though IDs may grow faster visually.
7. **Frontend `HealthPanel.jsx` Label (Requirement 1 Awareness)**:
   - `frontend/src/components/HealthPanel.jsx:44` renders the hardcoded row label `"PostgreSQL"` for `comp("database")`. Per Requirement 1 (*Preserve the existing frontend UI, design, styling and navigation* and *Do not change the frontend*), **do not touch `HealthPanel.jsx`** unless you explicitly approve updating that label later. Similarly, `backend/app/services/health_service.py` messages (`"PostgreSQL is reachable."`) and `e2e/e2e_workflow.py:339` check `"PostgreSQL"` — update `health_service.py` carefully or keep API contract compatible with `HealthPanel.jsx`.

---

## 9. Testing Plan Covering All Existing Features

Once implementation is approved, run the full verification suite against a local MySQL 8.0 / TiDB test instance (`*_test` database, never production TiDB or Neon):

1. **Test Suite Updates & Execution (`pytest` in `backend/`)**:
   - `test_database.py`: Schema, FKs, indexes, `JSON` column types, `Double` precision, `DATETIME(6)`.
   - `test_migration_reversibility.py`: Full `base -> f1a2b3c4d5e6 -> f7a9b1c3d5e7 -> head` upgrade, downgrade, and re-upgrade on MySQL/TiDB.
   - `test_prediction.py` & `test_feature_engineering.py`: All 23 inputs, defaults, categories, Random Forest probability (`0.83479`), SHAP additivity (`1e-6`), and `ORIGINAL_SHA256.txt` verification.
   - `test_consistency.py` & `scripts/verify_prediction_consistency.py`: Stored prediction re-scoring within `1e-9` tolerance and read-only session enforcement.
   - `test_bulk_prediction.py` & `test_bulk_detailed.py`: CSV upload (up to 5,000 rows), batch commit, error rows JSON, CSV/error-report downloads, bulk-vs-single probability parity (`< 1e-12`).
   - `test_analytics_ranges.py`: Date presets, `Asia/Kolkata` / `Asia/Calcutta` midnight boundaries, `day`/`week`/`month` trends, period comparison, `input-statistics` (mean/median/min/max including `JSON` nulls), historical dataset isolation.
   - `test_nextpay_features.py`: Financial health, utilisation, payment trends, behaviour profiles, anomaly monitor + review persistence, watchlist add/list/remove/deduplication, portfolio insights.
   - `test_v12_features.py`: Rule-based suggestions, what-if simulation (non-persisted), customer history, actual outcome tracking + verified accuracy, CSV preview, Risk Summary PDF.
   - `test_disputes.py` & `scripts/verify_disputes.py`: Dispute creation, original data immutability, status transitions (`Received -> Under Review -> Resolved / Rejected`), search/filtering, summary counts, customer dispute overview.
   - `test_public_workspace.py`: Singleton workspace user, legacy record visibility, CORS, security headers, rate limiting (`429` + `Retry-After`).
   - `test_rate_limit_and_cleanup.py`: Concurrent `ThreadPoolExecutor` atomic rate-limit increments, fail-closed `503` on DB failure, expired rate-limit pruning, cron endpoint auth, Vercel config check.
   - `test_auth.py`, `test_rbac.py`, `test_audit_extended.py`, `test_integrity.py`, `test_health.py`, `test_reports.py`, `test_reports_extended.py`, `test_compare.py`.
2. **Frontend Unit Tests (`npm test` in `frontend/`)**:
   - Verify all existing Vitest suites (`app.test.jsx`, `disputes.test.jsx`, `enhancements.test.jsx`, `nextpay.test.jsx`, `v12.test.jsx`) pass with zero changes.
3. **End-to-End Playwright Verification (`e2e/e2e_workflow.py`)**:
   - Run all 29 browser workflow steps against local backend connected to TiDB/MySQL test DB + frontend.

---

## 10. Deployment Changes Required for Vercel

1. **Environment Variables (Vercel Project Settings — Backend)**:
   - Update `DATABASE_URL` to the TiDB Cloud `mysql+pymysql://...` connection string (do **not** commit credentials).
   - Provide TLS CA configuration without relying on gitignored `backend/certs/ca.pem`:
     - **Recommended**: Set `DB_SSL_CA_PEM` (contents of TiDB root CA cert) or use `certifi.where()` / system CA bundle if TiDB Cloud's certificate chain validates against Mozilla/Debian root CAs (verify against TiDB Cloud Serverless endpoint before deployment).
     - Alternatively, un-ignore and commit `backend/certs/ca.pem` (public CA certificate, not a secret) and update `backend/vercel.json` `includeFiles` to `"{artifacts/**,certs/**}"` (updating `test_rate_limit_and_cleanup.py:207` accordingly).
   - Keep all existing environment variables unchanged (`JWT_SECRET_KEY`, `EXPECTED_MODEL_SHA256`, `MODEL_PATH`, `MODEL_VERSION`, `FRONTEND_URL`, `RATE_LIMIT_ENABLED`, `RATE_LIMIT_HASH_SECRET`, `CRON_SECRET`, etc.).
2. **Vercel Serverless Packaging (`backend/vercel.json`)**:
   - Region `"sin1"` (Singapore) aligns well with Asia-Pacific TiDB Cloud clusters; verify TiDB Cloud cluster region matches or sits near `sin1` to minimize TLS + query latency.
   - Cron job `/api/internal/cron/demo-cleanup` (`0 3 * * *`) requires the `demo_cleanup_service.py` MySQL/TiDB `DELETE` fix before deployment.
3. **Database Migration Execution**:
   - Vercel does not run `alembic upgrade head` automatically on deploy (`vercel.json` serves `app/main.py` directly, unlike `Dockerfile`). Run `alembic upgrade head` against TiDB Cloud manually/CI before switching `DATABASE_URL` on Vercel.
4. **Frontend Deployment (`frontend/wrangler.jsonc` on Cloudflare Workers)**:
   - No changes required if the backend remains at the same Vercel domain (`VITE_API_URL=https://nextpay-backend.vercel.app`). Keep Neon production deployment untouched on the main branch until `feature/mysql-migration` is verified.
