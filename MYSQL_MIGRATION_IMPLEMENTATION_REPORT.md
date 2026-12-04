# NextPay — PostgreSQL to TiDB Cloud (MySQL-Compatible) Migration Implementation Report

> **Branch:** `feature/mysql-migration` (`91cec2fdb4c538297092e5e4b81ecbb87af8acd9`)
> **Status:** All code changes, regression tests (`226` backend, `53` frontend), live TiDB migration/parity (`nextpay_migration_test2`, `0` discrepancies), local FastAPI smoke test (`32/32`), and **Vercel Preview deployment + live endpoint verification (`19/19` endpoints `200 OK`) PASSED**. Production Vercel (`nextpay-backend.vercel.app`), Neon PostgreSQL (`neondb`), TiDB `nextpay`, and Cloudflare frontend remain completely untouched. Awaiting separate approval before any Production cutover.

---

## 1. Executive Summary

1. All PostgreSQL-to-TiDB compatibility changes identified in [MYSQL_MIGRATION_AUDIT.md](file:///c:/Users/HP/Downloads/NextPay-github-sync/MYSQL_MIGRATION_AUDIT.md) are implemented on `feature/mysql-migration`.
2. Initial live testing on `nextpay-mysql-test` (`8.0.11-TiDB-v8.5.3-serverless`, database `nextpay`) verified Alembic `upgrade head` (`f1a2b3c4d5e6`), `JSON`/`DOUBLE`/`DATETIME(6)` schema types, FK enforcement, `RateLimit` `ON DUPLICATE KEY UPDATE`, and `health_service.check_database()`, while surfacing **3 script/verification bugs** during data transfer and consistency checks.
3. All **3 bugs** have now been fixed in code and covered by regression tests, with zero modifications to Neon PostgreSQL, TiDB `nextpay` data (after stopping), `frontend/`, ML artifacts (`backend/app/ml/`, `backend/artifacts/`, `backend/original_ml_files/`), or Vercel/Cloudflare deployments.

---

## 2. Files Changed & Added

### 2.1 Modified Files (`33` tracked files)
| Area | Files |
|---|---|
| Dependencies & Env Template | `backend/requirements.txt`, `backend/.env.example` |
| Config, Engine, TLS, & Models | `backend/app/config.py`, `backend/app/database.py`, `backend/app/models.py` |
| Services, Middleware, Utils, & Routes | `backend/app/main.py` (Vercel Python runtime OpenTelemetry disable on `FastAPI(...)`), `backend/app/services/rate_limit_service.py`, `backend/app/services/analytics_service.py`, `backend/app/services/outcome_service.py`, `backend/app/services/demo_cleanup_service.py`, `backend/app/services/report_service.py`, `backend/app/services/health_service.py`, `backend/app/services/workspace_service.py`, `backend/app/middleware/rate_limit.py`, `backend/app/utils/timezones.py`, `backend/app/routes/system.py` |
| Alembic Migrations | `backend/alembic/env.py`, `backend/alembic/versions/8fbf10f0496e_initial_schema.py`, `backend/alembic/versions/b7c1e2d4a9f0_enhancements_rbac_audit_integrity.py`, `backend/alembic/versions/c3d5f7a9b1e2_prediction_outcomes.py`, `backend/alembic/versions/d5e7a9c1b3f4_watchlist_and_anomaly_reviews.py`, `backend/alembic/versions/e6f8a0b2c4d6_customer_data_disputes.py`, `backend/alembic/versions/f7a9b1c3d5e7_visitor_security.py`, `backend/alembic/versions/f1a2b3c4d5e6_public_shared_workspace.py` |
| CLI & E2E Scripts | `backend/scripts/verify_prediction_consistency.py`, `e2e/e2e_workflow.py` |
| Backend Tests | `backend/tests/conftest.py`, `backend/tests/helpers.py`, `backend/tests/test_audit_extended.py`, `backend/tests/test_consistency.py`, `backend/tests/test_database.py`, `backend/tests/test_health.py`, `backend/tests/test_migration_reversibility.py`, `backend/tests/test_rate_limit_and_cleanup.py` |

### 2.2 New Files Added
- `MYSQL_MIGRATION_AUDIT.md` — Pre-implementation audit report.
- `backend/scripts/migrate_pg_to_tidb.py` — Read-only-source Neon PostgreSQL → TiDB Cloud data transfer & parity verification tool.
- `backend/tests/test_mysql_tidb_compatibility.py` — MySQL/TiDB compatibility & regression test suite (`11` tests).
- `MYSQL_MIGRATION_IMPLEMENTATION_REPORT.md` — This report.

### 2.3 Explicitly Untouched (`git diff --stat` verified `0` changes)
- `frontend/`
- `backend/app/ml/`, `backend/artifacts/`, `backend/original_ml_files/`
- `backend/.env`, `backend/.env.mysql`, Neon PostgreSQL, and existing Vercel / Cloudflare Workers deployments.

---

## 3. Live-Testing Issues Found & Code Fixes Applied

### Fix 1 — JSON Double Encoding (`backend/scripts/migrate_pg_to_tidb.py`)
- **Root Cause**: `_normalize_row()` manually called `json.dumps(val)` before `dc.execute(dt.insert(), payloads)`. Because SQLAlchemy's reflected `JSON` column already runs `json.dumps()` in its bind processor, values were double-encoded as JSON string literals inside TiDB `JSON` columns (`'"{\\"AGE\\": 35, ...}"'`), causing ORM reads to return `str` instead of `dict`. Additionally, `_compare_values()` previously parsed `str` via `json.loads()`, masking string-encoded JSON.
- **Fix Applied**:
  - Updated `_normalize_row()` to preserve Python `dict`/`list` values (and parse `str` via `json.loads()` if a string ever arrives) without calling `json.dumps()` prior to SQLAlchemy's `JSON` bind processor.
  - Updated `_compare_values(..., expect_json=True)` and `_json_equal()` to strictly require `isinstance(..., (dict, list))` so a JSON string is never accepted as a valid JSON object/array.
  - Expanded `_PARITY_COLUMNS` in `verify_parity()` to validate all 7 JSON columns (`users.settings`, `model_versions.metadata`, `bulk_uploads.error_rows`, `predictions.{original_input_data, engineered_features, explanation}`, `audit_logs.metadata`).
- **Regression Coverage**: `test_migration_script_normalization_and_double_precision` tests all 7 JSON columns through `mysql.JSON().bind_processor(...)` and asserts strict rejection of JSON strings in `_compare_values()`.

### Fix 2 — Reflected MySQL/TiDB `DOUBLE` Precision (`backend/scripts/migrate_pg_to_tidb.py`)
- **Root Cause**: `MetaData.reflect(bind=dst_engine)` reflects MySQL/TiDB `DOUBLE` columns as `DOUBLE(asdecimal=True)`, which rounds values to 10 decimal places (`Decimal('0.0494083329')`), causing false-positive mismatches against 18-digit IEEE 754 floats (`0.049408332925107275`) even though TiDB stored exact `DOUBLE` values (`diff = 0.000e+00`).
- **Fix Applied**:
  - Added `_coerce_reflected_float_columns(metadata)` called in both `verify_parity()` and `transfer_data()` to set `col.type.asdecimal = False` on all reflected `Float`/`DOUBLE` columns.
  - Updated `_normalize_row()` and `_compare_values()` to preserve Python `float` precision.
- **Regression Coverage**: `test_migration_script_normalization_and_double_precision` proves reflected `mysql.DOUBLE(asdecimal=True)` and `mysql.FLOAT(asdecimal=True)` columns are coerced to `asdecimal=False` and preserve 18-digit floats (`0.049408332925107275`) within `< 1e-15`, while rejecting 10-digit truncated `Decimal('0.0494083329')`.

### Fix 3 — TiDB Serverless Read-Only Verification (`backend/scripts/verify_prediction_consistency.py`)
- **Root Cause**: TiDB v8.5.3 Serverless rejected `SET SESSION TRANSACTION READ ONLY` with `pymysql.err.NotSupportedError: (1235, 'function READ ONLY has only noop implementation in tidb now, use tidb_enable_noop_functions to enable these functions')`.
- **Fix Applied**:
  - Implemented `readonly_session(target_engine)` context manager:
    - **PostgreSQL**: preserves `SET TRANSACTION READ ONLY` and `db.rollback()`.
    - **MySQL 8.0**: runs `SET SESSION TRANSACTION READ ONLY` and restores `READ WRITE` in `finally`.
    - **TiDB Serverless (Error 1235)**: catches Error 1235 / `"READ ONLY"` `DBAPIError`, attaches a `before_cursor_execute` SQL guard blocking all non-`SELECT`/`SHOW`/`EXPLAIN`/`DESCRIBE`/`DESC`/`WITH` statements, attaches a `before_flush` ORM guard blocking session flushes/commits, and always rolls back in `finally`.
- **Regression Coverage**: `test_verify_consistency_tidb_error_1235_readonly_fallback` simulates Error 1235 on `SET SESSION TRANSACTION READ ONLY` and verifies `SELECT` succeeds while both `UPDATE` SQL and ORM `db.flush()` raise `RuntimeError`.

---

## 4. Verification & Test Results

| Suite / Check | Scope | Result | Timing |
|---|---|---|---|
| Targeted Regression Suite | `tests/test_mysql_tidb_compatibility.py` + `tests/test_consistency.py` | **13 passed** | 8.19s |
| Full Backend Suite | `backend/` (`pytest -q` after `main.py` telemetry update) | **226 passed** | 226.95s |
| Full Frontend Suite | `frontend/` (`npm test` / Vitest across 5 files) | **53 passed** | 8.65s |
| Live TiDB Schema (`nextpay_migration_test2`) | `nextpay-mysql-test` (`nextpay_migration_test2`, `8.0.11-TiDB-v8.5.3-serverless`) — `alembic upgrade head` (`f1a2b3c4d5e6`), 14 tables, `json`/`double`/`datetime(6)` types, all PKs/FKs/indexes/unique constraints, `utf8mb4_bin` collation verified | **Passed** | — |
| Live Data Transfer (`nextpay_migration_test2`) | `python scripts/migrate_pg_to_tidb.py --transfer --replace-bootstrap` (Neon `neondb` → `nextpay_migration_test2`; exit code `0`) | **Passed** (`0` discrepancies) | — |
| Standalone Parity Check (`nextpay_migration_test2`) | `python scripts/migrate_pg_to_tidb.py --verify-only` across all 13 `TABLE_ORDER` tables | **Passed** (`0` discrepancies) | — |
| Prediction Consistency (`nextpay_migration_test2`) | `python scripts/verify_prediction_consistency.py` against `nextpay_migration_test2` (SHA-256 `ef00ea536cab...`, `12/12` predictions checked) | **Passed** (`max diff 1.110e-16`) | — |
| Live FastAPI Read-Only Smoke Test (`nextpay_migration_test2`) | `TestClient(app)` against live TiDB `nextpay_migration_test2` (`readonly_session`, `RATE_LIMIT_ENABLED=false`) across `31` pure-read `GET` routes + `POST /api/predict/bulk/preview` (`0` DB mutations) | **32/32 passed** | — |
| Vercel Preview Deployment (`nextpay-backend`, `91cec2f`) | `nextpay-backend-1efq803eq-deekshithpathakota-2395.vercel.app` (`dpl_2i2bdt1Y9TAdeGopd77FjYViwNTj`, Preview-only env → `nextpay_migration_test2` + `DB_SSL_CA_PEM`). Tested `19/19` endpoints (`/api/health`, `/docs`, `/api/model/*`, `/api/predictions*`, `/api/analytics/*`, `/api/audit-logs`) | **19/19 passed (`200 OK`)** | — |
| Existing `nextpay` & Neon State | `nextpay` left untouched as historical first-attempt record; Neon PostgreSQL (`neondb`) left untouched (`READ ONLY` checks only); Production Vercel (`nextpay-backend.vercel.app`, `dpl_5ykxHCK3jGGsb4wv76PsZPgFJ1Xn`, `HTTP 200 OK`) & Cloudflare deployments untouched. Pre-transfer `mysqldump` backup preserved (`19,338` bytes, SHA-256 `9cdc60b582f6973799e5d3a695403f852168e2e782690470056f708a68cd20d6`). | **Untouched** | — |

### 4.1 `customer_reference` Collation Investigation (`nextpay_migration_test2`)
- **Database & Session Defaults**: `INFORMATION_SCHEMA.SCHEMATA` and `SHOW VARIABLES` (`collation_server`, `collation_database`, `collation_connection`) all report **`utf8mb4` / `utf8mb4_bin`**.
- **Column Collations**: `customer_reference` across `predictions`, `watchlist_entries`, `customer_data_disputes`, and `public_workspace_watchlist_archive` is `varchar(64)` with `COLLATION_NAME = 'utf8mb4_bin'`.
- **Parity Verification**:
  - TiDB `('CUST-1' COLLATE utf8mb4_bin) = ('cust-1' COLLATE utf8mb4_bin)` → `0` (`False`), matching Neon PostgreSQL (`'CUST-1' = 'cust-1'` → `False`).
  - Exact lookups (`customer_reference == ref`) and `uq_watchlist_user_customer` remain strictly case-sensitive like PostgreSQL, while `.ilike()` search queries compile to `lower(col) LIKE lower(...)` and remain case-insensitive.
  - **Conclusion**: Zero collation risk; no schema changes required.

### 4.2 Live Transfer & Verification Results (`nextpay_migration_test2`)
- **Pre-Transfer Checks**: Verified `backend/.env.mysql` points to `nextpay_migration_test2`, Neon source DB is `neondb` (PostgreSQL `18.7`), target Alembic revision is `f1a2b3c4d5e6`, only the 1 bootstrap row (`id=1`, `email='public-workspace@nextpay.local'`, `role='USER'`) existed in `users`, and all other 12 business/archive tables had `0` rows.
- **Transfer Execution**: `python scripts/migrate_pg_to_tidb.py --transfer --replace-bootstrap` exited **`0`** with `Parity verification PASSED with zero discrepancies.` and `alembic_version = [('f1a2b3c4d5e6',)]`.
- **Source (`neondb`) vs Target (`nextpay_migration_test2`) Row Counts & PK Ranges**:
  - `users`: src `3` (`id: 1..3`) | dst `3` (`id: 1..3`)
  - `model_versions`: src `1` (`id: 1..1`) | dst `1` (`id: 1..1`)
  - `bulk_uploads`: src `0` | dst `0`
  - `predictions`: src `12` (`id: 1..12`) | dst `12` (`id: 1..12`)
  - `prediction_outcomes`: src `0` | dst `0`
  - `watchlist_entries`: src `0` | dst `0`
  - `anomaly_reviews`: src `0` | dst `0`
  - `customer_data_disputes`: src `0` | dst `0`
  - `audit_logs`: src `143` (`id: 1..143`) | dst `143` (`id: 1..143`)
  - `rate_limits`: src `67` | dst `67` (`pk=['bucket_key', 'window_start']`)
  - `public_workspace_ownership_backup`: src `0` | dst `0`
  - `public_workspace_watchlist_archive`: src `0` | dst `0`
  - `public_workspace_anomaly_archive`: src `0` | dst `0`
- **Standalone Parity Verification (`--verify-only`)**: Exited **`0`** (`Parity verification PASSED with zero discrepancies.`).
- **ORM JSON Deserialization Check (`nextpay_migration_test2`, read-only)**:
  - `User.settings`: `3/3` non-null, `types=['dict']`, `str_count=0`
  - `ModelVersion.meta`: `1/1` non-null, `types=['dict']`, `str_count=0`
  - `Prediction.original_input_data`: `12/12` non-null, `types=['dict']`, `str_count=0`
  - `Prediction.engineered_features`: `12/12` non-null, `types=['dict']`, `str_count=0`
  - `Prediction.explanation`: `12/12` non-null, `types=['dict']`, `str_count=0`
  - `AuditLog.meta`: `143/143` non-null, `types=['dict']`, `str_count=0`
- **`DOUBLE` Precision & UTC `DATETIME(6)` Parity**:
  - Across all `12/12` predictions and `1/1` model version: `max_prob_diff = 0.000e+00`, `max_thr_diff = 0.000e+00`, `model_version.threshold diff = 0.0`, and `ts_mismatches = 0` (exact UTC microsecond parity confirmed).
- **Prediction Consistency (`scripts/verify_prediction_consistency.py`)**:
  - Exited **`0`** under read-only guards (`Model Random Forest (ef00ea536cab...) verified against EXPECTED_MODEL_SHA256. Checked 12 stored predictions: 12 consistent, 0 with discrepancies. Largest absolute probability difference: 1.110e-16 (tolerance 1e-09).`).
- **Live FastAPI Read-Only Smoke Test (`nextpay_migration_test2`)**:
  - Verified **`32/32`** endpoints (`HTTP 200 OK`) against live TiDB `nextpay_migration_test2` using `TestClient(app)` with `readonly_session` and `RATE_LIMIT_ENABLED=false` (health/system, model info/metrics/importance, predictions list/detail/financial-analysis/suggestions/history/outcome, all 8 analytics routes, financial anomalies/portfolio/watchlist, disputes, bulk uploads/template/preview, audit logs), confirming **`0`** DB mutations across all 13 `TABLE_ORDER` tables and `prob=0.049408332925107275` / `inputs=dict(23)` / `shap=dict` on `/api/predictions/1`.
- **Warnings / Mismatches / Skipped Records**: None (`0` skipped records, `0` discrepancies, `0` warnings).

### 4.3 Vercel Preview Deployment & Testing (`feature/mysql-migration`)
- **Latest Verified Commit**: `91cec2fdb4c538297092e5e4b81ecbb87af8acd9` (`91cec2f` — `Disable FastAPI native telemetry for Vercel Python runtime`, adding `telemetry={"tracing": False, "metrics": False, "logs": False}` in `backend/app/main.py`), building on `83cd03c4a4ab3c2ae76a0ea0db89391b17f68c0a`.
- **Vercel Project Inspection**:
  - Project: `deekshithpathakota-2395/nextpay-backend` (`prj_olkJ60KLPpDeEiyMYLujoL0vphaT`)
  - Root Directory: `backend` (matches), Framework Preset: `FastAPI` (`sin1` region)
  - Note on Git Link: Vercel's Git Integration is linked to `deekshithpathakota-ai/NextPay` (`Production Branch: feature/public-demo-vercel`) rather than `Kalyanram-svg/NextPay_.git`; therefore Preview builds were deployed via Vercel CLI from an isolated clean `git worktree` (with zero local `.env`, `.env.mysql`, `certs/`, or temporary files uploaded).
- **Preview-Only Environment Configuration (`environments = Preview` ONLY)**:
  - Secrets configured (not logged): `DATABASE_URL` (TiDB `nextpay_migration_test2`), `DB_SSL_CA_PEM` (from `backend/certs/ca.pem`), `JWT_SECRET_KEY`, `RATE_LIMIT_HASH_SECRET`, `CRON_SECRET`.
  - Non-secret Config set: `DB_SSL_VERIFY=true`, `DB_POOL_RECYCLE=300`, `DB_CONNECT_TIMEOUT=10`, `MODEL_PATH=artifacts/credit_default_best_model_final.pkl`, `EXPECTED_MODEL_SHA256=ef00ea536cab988eaaddd66de61179ed5b93941a20d71c21df8b89a40de4ee0b`, `MODEL_VERSION=1.0.0`, `FRONTEND_URL`, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`, `DEMO_MODE_ENABLED=false`, `DEMO_MODE_ALLOW_TEST_CLIENTS=false`, `PUBLIC_REGISTRATION_ENABLED=false`, `RATE_LIMIT_ENABLED=true`, `TRUST_PROXY_HEADERS=false`, `BULK_MAX_FILE_MB=4.0`, `DEMO_RETENTION_DAYS=30`, `OTEL_SDK_DISABLED=true`.
  - All `16` existing **`Production`** environment variables remain completely unchanged.
- **Preview Deployments**:
  - Earlier Preview (`83cd03c`, before `main.py` telemetry fix): `https://nextpay-backend-534r0xa3t-deekshithpathakota-2395.vercel.app` / `https://nextpay-backend-hg3axkrak-deekshithpathakota-2395.vercel.app` — startup connected to TiDB, HTTP hit Vercel runtime OpenTelemetry `_logs.get_logger()` `TypeError` (`HTTP 500`).
  - **Latest Passing Preview (`91cec2f`)**: **`https://nextpay-backend-1efq803eq-deekshithpathakota-2395.vercel.app`** (`dpl_2i2bdt1Y9TAdeGopd77FjYViwNTj`, state `READY`, `environment: preview`, `target: null`, `productionUrl: null`, `deploymentProtection: ["vercel_authentication"]`).
- **Live Preview Endpoint Verification (`vercel curl` against `dpl_2i2bdt1Y9TAdeGopd77FjYViwNTj`)**:
  - **`19/19` endpoints passed (`200 OK`)**:
    - `GET /api/health` → `status: "ok"`, `database: CONNECTED — "TiDB (MySQL) is reachable."`, `model_loaded: True`, `artifact_integrity: VERIFIED`, `prediction_service: OPERATIONAL` (`test_probability: 0.231759`, `latency_ms: 22.9`)
    - `GET /docs` → `200 OK` (`1000` bytes Swagger UI HTML)
    - `GET /api/system/health`, `GET /api/system/status` → `200 OK`
    - `GET /api/model/info`, `GET /api/model/versions`, `GET /api/model/integrity` (`status: VERIFIED`, `verified: True`) → `200 OK`
    - `GET /api/predictions` (`total: 12`, `items: 12`), `GET /api/predictions/1` (`ref: CS-20261203-155145`, `default_probability: 0.049408332925107275`, `inputs: 23`, `has_shap: True`), `GET /api/predictions/1/history`, `GET /api/predictions/1/financial-analysis` → `200 OK`
    - `GET /api/analytics/summary` (`total`, `predicted_default`, `predicted_non_default`, `risk`, `average_probability`, `last_prediction_at`), `/api/analytics/risk-distribution`, `/api/analytics/trends`, `/api/analytics/financial-behaviour`, `/api/analytics/period-comparison`, `/api/analytics/input-statistics`, `/api/analytics/historical` → `200 OK`
    - `GET /api/audit-logs` (`total: 147`, `items: 25`) → `200 OK`
  - **TiDB Connection Proof (`nextpay_migration_test2`, NOT Neon)**:
    - Read-only check on `nextpay_migration_test2` confirmed `DATABASE() = 'nextpay_migration_test2'`, `VERSION() = '8.0.11-TiDB-v8.5.3-serverless'`, `model_versions.last_verification_status = 'VERIFIED'`, `last_verified_at = 2026-12-04 17:46:56.487018`, and `rate_limits = 70` (live TiDB rate limiting active during Preview requests).
  - **Production Untouched Check**: `GET https://nextpay-backend.vercel.app/api/health` returned `200 OK` with `"PostgreSQL is reachable."` and all `16` Production env vars unchanged.

---

## 5. Production Cutover Plan (Approved Planning Only — Not Yet Executed)

> **Important**: No production database, Vercel Production environment variable, Production deployment/alias, or Cloudflare deployment has been modified in this stage. Execution requires separate explicit approval.

### 5.1 Current Production Neon PostgreSQL Inventory (Read-Only Inspection)
- **Database Identity**: `neondb`, schema `public`, PostgreSQL `18.7` (`sslmode` + `channel_binding` enabled), Alembic revision `f1a2b3c4d5e6`.
- **Total Neon DB Storage**: `9,240,576` bytes (`8.81 MB`).
- **NextPay Application Tables (`~868 KB` total / `~279 KB` heap) & Current Row Counts**:
  - `users`: `3` (`users_id_seq = 3`, `65,536` B)
  - `model_versions`: `1` (`model_versions_id_seq = 1`, `229,376` B)
  - `predictions`: `12` (`predictions_id_seq = 12`, `139,264` B)
  - `audit_logs`: `143` (`audit_logs_id_seq = 143`, `163,840` B)
  - `rate_limits`: `67` (`90,112` B)
  - Empty business/archive tables (`0` rows each): `bulk_uploads`, `prediction_outcomes`, `watchlist_entries`, `anomaly_reviews`, `customer_data_disputes`, `public_workspace_ownership_backup`, `public_workspace_watchlist_archive`, `public_workspace_anomaly_archive`.
  - `alembic_version`: `1` (`f1a2b3c4d5e6`, `24,576` B).
  - Non-NextPay Neon starter table: `playing_with_neon` (`40` rows, `32,768` B) — **excluded** by `TABLE_ORDER` in `migrate_pg_to_tidb.py`.

### 5.2 Target Production TiDB Cloud Database Design
- **Database Name**: Dedicated fresh empty database (e.g., `nextpay_prod`) on TiDB Cloud in AWS Singapore (`ap-southeast-1.prod.aws.tidbcloud.com`), matching Vercel function region `sin1` (`backend/vercel.json`) and TiDB v8.5.3 Serverless (`utf8mb4_bin` collation, `+00:00` session UTC).
- **Isolation & Access Controls**:
  - Keep existing `nextpay` and `nextpay_migration_test2` test databases untouched/isolated.
  - Provision a dedicated least-privilege SQL user scoped strictly to `nextpay_prod.*` (runtime `SELECT, INSERT, UPDATE, DELETE`; schema setup via migration role or scoped `CREATE, ALTER, INDEX, REFERENCES, DROP` during Alembic only), requiring TLS 1.2+ (`verify_mode=CERT_REQUIRED`, hostname check enabled, CA verified via `DB_SSL_CA_PEM`).
  - Configure TiDB Cloud IP access list / authorized networks and automated daily cloud backups on the production cluster/branch.

### 5.3 Storage Sizing & Migration Risks
- **Expected Storage**: Current application data (`226` rows across `13` tables + `1` Alembic row) requires **`< 1 MB` logical / `< 5 MB` compressed TiKV storage**, well inside TiDB Serverless base storage (`5 GB` free tier) with large headroom for `predictions` (`JSON` SHAP explanations + 23 inputs), `audit_logs`, and `rate_limits`.
- **Identified Migration & Cutover Risks + Mitigations**:
  1. **Dual-Write Drift During Cutover Window**: Any live writes to Neon (`predictions`, `audit_logs`, `rate_limits`) after `migrate_pg_to_tidb.py --transfer` starts and before Vercel cutover would be missed in TiDB. **Mitigation**: Pause writes or run pre-cutover snapshot + final parity verify immediately before flipping Vercel Production `DATABASE_URL` and deploying `91cec2f`; compare Neon vs TiDB counts right after cutover.
  2. **Vercel Production Code vs Env Ordering**: Currently Production (`dpl_5ykxHCK3jGGsb4wv76PsZPgFJ1Xn`) runs older Neon-era code without `PyMySQL` TLS (`DB_SSL_CA_PEM`), `DOUBLE`/`DATETIME(6)` fixes, or `FastAPI(telemetry=...)`. Updating `DATABASE_URL` to TiDB *before* deploying `feature/mysql-migration` code would break Production. **Mitigation**: Deploy `91cec2f` (which supports **both** PostgreSQL and MySQL/TiDB via `app/database.py` + `models.py`) to Production as a 2-step zero-downtime canary: Step A deploys `91cec2f` while `DATABASE_URL` stays on Neon; Step B freezes writes, transfers Neon → `nextpay_prod`, switches `DATABASE_URL` + `DB_SSL_CA_PEM` in Production, and redeploys to eliminate simultaneous code + DB blast radius.
  3. **Vercel Git Integration Repo Mismatch**: `nextpay-backend` Git integration points to `deekshithpathakota-ai/NextPay` (`Production Branch: feature/public-demo-vercel`), while active work is on `Kalyanram-svg/NextPay_` (`feature/mysql-migration`). **Mitigation**: Deploy Production from an isolated clean `git worktree` of the verified commit via `vercel deploy --prod` (zero `.env`/cert files uploaded), or re-link Vercel Git integration after cutover.
  4. **TiDB Cached `AUTO_INCREMENT` ID Allocation**: TiDB Serverless allocates `AUTO_INCREMENT` blocks in batches (e.g., `30001+` on new inserts). Existing migrated IDs (`1..3`, `1..12`, `1..143`) remain preserved (`100%` parity), while subsequent new inserts get monotonic IDs `>= next block`. App logic does not assume contiguous IDs (`ORDER BY created_at, id`).
  5. **`RateLimit` Table Accumulation**: `rate_limits` currently has `67` historical rows (`window_start` buckets); expired rows are pruned by periodic cleanup and `pk=['bucket_key', 'window_start']` has no sequence dependency.

### 5.4 Pre-Migration Backup & Restore Strategy
1. **Neon PostgreSQL Pre-Cutover Backups (Local + Neon Snapshot)**:
   - Take a Neon console branch/snapshot of `neondb` (`pre-tidb-cutover-2026-12-04`) so Neon can restore instantaneously.
   - Take a local compressed + plain SQL backup using PostgreSQL 18 `pg_dump.exe` (`C:\Program Files\PostgreSQL\18\bin\pg_dump.exe`) without printing credentials:
     - `pg_dump --format=custom --no-owner --no-privileges --file="<backup_dir>\neondb_pre_cutover.dump" "$env:DATABASE_URL"`
     - Record SHA-256 checksum of `.dump`.
     - Restore command (if ever needed against a clean Neon branch): `pg_restore --clean --if-exists --no-owner --no-privileges --dbname="$TARGET_PG_URL" neondb_pre_cutover.dump`.
2. **Pre-Cutover Freeze / Check**: Confirm active Neon row counts immediately before `migrate_pg_to_tidb.py --transfer`.

### 5.5 Exact Production Migration Commands (Run Only After Approval)
*(Run from `backend/` with `.venv` active; load `SOURCE_DATABASE_URL` from `.env`, `TARGET_DATABASE_URL` for `nextpay_prod`, and `DB_SSL_CA=certs/ca.pem` in process env without echoing secrets):*
1. **Create fresh empty database `nextpay_prod` on TiDB Cloud** (`CREATE DATABASE nextpay_prod CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;`) and verify `0` tables exist.
2. **Initialize schema via Alembic**:
   - `alembic upgrade head` (target `f1a2b3c4d5e6`)
   - `alembic current`
3. **Dry run (read-only)**:
   - `python scripts/migrate_pg_to_tidb.py --dry-run`
4. **Data transfer (replacing only the `f1a2b3c4d5e6` bootstrap row in `users`)**:
   - `python scripts/migrate_pg_to_tidb.py --transfer --replace-bootstrap`
5. **Standalone parity verification**:
   - `python scripts/migrate_pg_to_tidb.py --verify-only`
6. **ML & Read-Only Consistency Verification**:
   - `python scripts/verify_prediction_consistency.py`

### 5.6 Production Verification Checklist
- **Schema & Revision**: `alembic_version = 'f1a2b3c4d5e6'`, `14` tables (`alembic_version` + `13` `TABLE_ORDER` tables; `playing_with_neon` absent), `utf8mb4_bin` collation, `DOUBLE`, `DATETIME(6)`, `JSON`.
- **Row Counts & Primary Keys**: Exact source vs target match across all `13` `TABLE_ORDER` tables (`users`, `model_versions`, `bulk_uploads`, `predictions`, `prediction_outcomes`, `watchlist_entries`, `anomaly_reviews`, `customer_data_disputes`, `audit_logs`, `rate_limits`, and `3` `public_workspace_*` tables), including `MIN(id)..MAX(id)` and composite PK `['bucket_key', 'window_start']` on `rate_limits`.
- **Foreign Keys & Constraints**: Verify zero orphan FKs (`predictions.user_id`, `predictions.model_version_id`, `predictions.bulk_upload_id`, `audit_logs.user_id`, `prediction_outcomes.*`, `watchlist_entries.*`, `anomaly_reviews.*`, `customer_data_disputes.*`) and unique constraints (`users.email`, `model_versions.artifact_checksum`, `uq_prediction_outcomes_prediction_id`, `uq_watchlist_user_customer`, `uq_anomaly_review`).
- **JSON Columns (`dict`/`list`, `str_count = 0`)**: `users.settings`, `model_versions.metadata`, `bulk_uploads.error_rows`, `predictions.original_input_data`, `predictions.engineered_features`, `predictions.explanation`, `audit_logs.metadata`.
- **Timestamps (`DATETIME(6)` UTC)**: `0` microsecond mismatches on `created_at`, `updated_at`, `last_activity_at`, `last_verified_at`, `window_start`, `expires_at`, `resolved_at`.
- **Numeric Precision (`DOUBLE`) & ML Consistency**: `0.0` / `< 1e-15` diff on `predictions.default_probability`, `predictions.threshold_used`, `model_versions.threshold`, `customer_data_disputes.{original,reported,verified}_value`; `verify_prediction_consistency.py` reports `100%` consistent within `< 1e-09` and `EXPECTED_MODEL_SHA256` `VERIFIED`.
- **Live Cutover Smoke Tests (`https://nextpay-backend.vercel.app`)**: `/api/health` (`"TiDB (MySQL) is reachable."`, `"VERIFIED"`, `"OPERATIONAL"`), `/docs`, `/api/predictions`, `/api/predictions/1`, `/api/analytics/*`, `/api/watchlist`, `/api/audit-logs`, plus live Cloudflare frontend (`https://nextpay-frontend.seelamkalyanram1622.workers.dev`) CORS check.

### 5.7 Vercel Production Environment Variable Cutover Plan
1. **Pre-Deploy Code Canary (Zero DB Risk)**: Deploy commit `91cec2f` cleanly to Production (`vercel deploy --prod` from detached clean worktree) *while Production `DATABASE_URL` still points to Neon*, confirming Production runs cleanly on PostgreSQL with the dual-dialect codebase and `telemetry=False`.
2. **Switch Production Env Vars (`--environment production --project nextpay-backend`)**:
   - **Update**: `DATABASE_URL` (`--sensitive`) → `mysql+pymysql://<prod_user>:<password>@<tidb_host>:4000/nextpay_prod` (region `ap-southeast-1`)
   - **Add**: `DB_SSL_CA_PEM` (`--sensitive`, from `certs/ca.pem`), `DB_SSL_VERIFY=true`, `DB_POOL_RECYCLE=300`, `DB_CONNECT_TIMEOUT=10`, `OTEL_SDK_DISABLED=true`
   - **Preserve unchanged**: `JWT_SECRET_KEY`, `RATE_LIMIT_HASH_SECRET`, `CRON_SECRET`, `FRONTEND_URL`, `VERCEL_SUPPORT_LARGE_FUNCTIONS`, `MODEL_PATH`, `EXPECTED_MODEL_SHA256`, `MODEL_VERSION`, `DEMO_MODE_ENABLED`, `DEMO_MODE_ALLOW_TEST_CLIENTS`, `PUBLIC_REGISTRATION_ENABLED`, `RATE_LIMIT_ENABLED`, `TRUST_PROXY_HEADERS`, `BULK_MAX_FILE_MB`, `DEMO_RETENTION_DAYS`.
3. **Trigger Production Redeploy (`vercel deploy --prod`)** from the clean `91cec2f` worktree so the new Production Lambda picks up the updated TiDB `DATABASE_URL` and `DB_SSL_CA_PEM`.
4. **Verify Production Alias**: Confirm `https://nextpay-backend.vercel.app/api/health` returns `200 OK` with `"TiDB (MySQL) is reachable."`.

### 5.8 Rollback Procedure & Explicit Safeguard (Restore Neon PostgreSQL Deployment)
1. **Explicit Post-Cutover Safeguard (Mandatory)**:
   - **If production traffic has written records to TiDB after cutover, do NOT simply switch back to Neon.** Any direct switch back would silently drop post-cutover TiDB writes or diverge state. First **freeze production writes** (maintenance mode / disable write routes or revoke write grant temporarily), **export and reconcile all post-cutover TiDB changes** (`predictions`, `audit_logs`, `prediction_outcomes`, `watchlist_entries`, `anomaly_reviews`, `customer_data_disputes`, `rate_limits`, `bulk_uploads`) into Neon, verify parity, and only then restore Neon traffic.
2. **Pre-Traffic / Zero-Write Failure Rollback (< 2 minutes)**:
   - If cutover fails during smoke checks before any new writes occur on TiDB, restore Vercel Production `DATABASE_URL` (`--environment production --sensitive --force`) to the original untouched Neon PostgreSQL connection string (`neondb`), run `vercel rollback dpl_5ykxHCK3jGGsb4wv76PsZPgFJ1Xn` (or `vercel deploy --prod` from `91cec2f`), and confirm `GET https://nextpay-backend.vercel.app/api/health` reports `"PostgreSQL is reachable."`.

---

## 6. Production Preparation Stage Results (Completed — No Data Transferred Yet)

1. **Neon Backup Branch (`pre-tidb-cutover`) & Verification Status**:
   - Branch `pre-tidb-cutover` was reported created by the user from the production branch in Neon.
   - **Verification gap (documented)**: Neither `neonctl` auth, `NEON_API_KEY`, a Neon plugin/MCP, nor a separate connection endpoint for `pre-tidb-cutover` is configured on this workstation (`backend/.env` points to the primary `neondb` production endpoint only). Consequently, `pre-tidb-cutover` branch metadata (parent branch) and branch-level SQL table counts could **not** be queried directly from this environment without credentials; these remain to be confirmed in the Neon Console (expecting `alembic_version = f1a2b3c4d5e6`, `users=3`, `model_versions=1`, `predictions=12`, `audit_logs=143`, `rate_limits=67`, remaining `8` NextPay tables `=0`).
   - **Re-verified on `neondb` & local backup**: Production `neondb` remains untouched (`alembic_version = f1a2b3c4d5e6`, identical `226` NextPay rows), and local custom backup `neondb_pre_cutover_20261204.dump` (`70,620` bytes) SHA-256 verified unchanged (`663fe7be97e09c405c45053977928158b791c01cb9a197646829e0b69985667d`).
2. **Custom `pg_dump` Backup & Verification (`neondb`)**:
   - Generated custom-format backup (`pg_dump --format=custom --no-owner --no-privileges`) outside the Git workspace:
     `C:\Users\HP\.gemini\antigravity\brain\988ee5ab-1b8d-4738-b4bd-3fc549ad24a1\scratch\neondb_pre_cutover_20261204.dump`
   - **File Size**: `70,620` bytes
   - **SHA-256**: `663fe7be97e09c405c45053977928158b791c01cb9a197646829e0b69985667d`
   - **`pg_restore --list` Inspection**: `138` TOC entries verified cleanly.
   - **`pg_restore -f -` Full SQL Extraction Verification**: Extracted `102,229` bytes covering all `15` `public` `CREATE TABLE` definitions (`14` NextPay tables + `playing_with_neon`) and exact `COPY` row counts matching `neondb` (`users=3`, `model_versions=1`, `predictions=12`, `audit_logs=143`, `rate_limits=67`, `alembic_version=1`, `playing_with_neon=40`, remaining `8` tables `=0`).
   - **Isolated Restore Validation Procedure**: Local PostgreSQL role `creditshield` on `localhost:5432` lacks `CREATEDB` (`InsufficientPrivilege` on `CREATE DATABASE nextpay_restore_verify`); therefore live `pg_restore` execution into a database must target an isolated pre-created scratch DB (e.g., Neon branch `restore-validation` or a local DB created by a PostgreSQL superuser) using:
     `pg_restore --no-owner --no-privileges --exit-on-error --dbname="<ISOLATED_PG_URL>" neondb_pre_cutover_20261204.dump`
     followed by row-count comparison and dropping the scratch DB.
3. **Dedicated Production TiDB Database (`nextpay_prod`) & Schema Initialization**:
   - Created fresh empty database `nextpay_prod` on TiDB Cloud Singapore (`ap-southeast-1.prod.aws.tidbcloud.com`) with `CHARACTER SET utf8mb4 COLLATE utf8mb4_bin`.
   - Verified `nextpay_prod` had `0` tables before migrations.
   - Created dedicated least-privilege runtime user (`<tenant>.nextpay_prod_app@%`) with **`REQUIRE SSL`** and strict grants: `GRANT SELECT, INSERT, UPDATE, DELETE ON nextpay_prod.*` (stored securely in gitignored `backend/.env.mysql.prod`, never printed/committed).
   - Verified runtime user connects over **`TLSv1.3`** (`TLS_AES_128_GCM_SHA256`), can query `users`, and is blocked from DDL (`CREATE TABLE` fails with MySQL Error `1142`).
   - Ran `alembic upgrade head` against `nextpay_prod` → all `7` migrations applied cleanly (`alembic_version = [('f1a2b3c4d5e6',)]`).
   - Confirmed `14` tables created and **`0` transferred customer rows** (`users = 1` Alembic bootstrap row `public-workspace@nextpay.local`, all other `12` business/archive tables `= 0`).
4. **Untouched Systems**:
   - Neon `ep-still-poetry-biv81080` data, TiDB `nextpay`, TiDB `nextpay_migration_test2`, Production Vercel (`nextpay-backend.vercel.app`), Production env vars, Cloudflare frontend, `frontend/`, and ML artifacts remain completely untouched.

---

## 7. Production Data Transfer & Verification Results (`ep-still-poetry-biv81080` → `nextpay_prod`)

- **Backup & Restore Verification**:
  - Verified production Neon backup: `C:\Users\HP\.gemini\antigravity\brain\988ee5ab-1b8d-4738-b4bd-3fc549ad24a1\scratch\neondb_ep-still-poetry-biv81080_20261205_003605.dump` (`49,957` bytes, SHA-256 `5956b823f71cc6d8c1ce51d5c427d821d2fe18e25118419df6b686e2fc44e5d8`).
  - Isolated restore test passed in separate Neon project `ep-tiny-bonus-bi2xbu1j` (`11` tables, `e6f8a0b2c4d6`, `0` discrepancies).
- **Schema Compatibility Updates**:
  - Updated `backend/scripts/migrate_pg_to_tidb.py` and `backend/tests/test_mysql_tidb_compatibility.py` (`227` backend tests passing) to handle `e6f8a0b2c4d6` → `f1a2b3c4d5e6` schema skew (`users.is_demo`, `users.last_activity_at`, post-transfer `public-workspace@nextpay.local` provisioning).
- **Transfer Execution (`nextpay_prod`)**:
  - Command: `python scripts/migrate_pg_to_tidb.py --transfer --replace-bootstrap` (migration admin user on `nextpay_prod`; source `ep-still-poetry-biv81080` read-only) → **`exit code: 0`**
  - Transferred rows: `users=2` (`id: 1, 2`), `model_versions=1` (`id: 1`), `audit_logs=25` (`id: 1..25`), remaining `10` tables `0` each; `playing_with_neon` (`40` rows) excluded; `public-workspace@nextpay.local` provisioned at `id=3` (`role='USER'`, `is_demo=False`, `settings={}`).
- **Post-Transfer Verification (`nextpay_prod`)**:
  - `python scripts/migrate_pg_to_tidb.py --verify-only`: **`exit code: 0`** (`Parity verification PASSED with zero discrepancies.`).
  - `python scripts/verify_prediction_consistency.py` (using least-privilege `.env.mysql.prod` `nextpay_prod_app`): **`exit code: 0`** (`Model Random Forest (ef00ea536cab...) verified against EXPECTED_MODEL_SHA256. Checked 0 stored predictions: 0 consistent, 0 with discrepancies. Largest absolute probability difference: 0.000e+00`).
  - **Runtime TLS & Read-Only Checks**: Connected via `nextpay_prod_app` over **`TLSv1.3`** (`TLS_AES_128_GCM_SHA256`), verified `alembic_version = 'f1a2b3c4d5e6'`, `14` tables, exact `dict` deserialization (`users.settings`, `model_versions.metadata`, `audit_logs.metadata` `25/25`), exact `threshold=0.5`, exact UTC `DATETIME(6)` microsecond parity (`0` mismatches), and `6/6` FastAPI read-only smoke endpoints (`/api/health` → `TiDB (MySQL) is reachable.`, `/docs`, `/api/model/integrity`, `/api/predictions`, `/api/analytics/summary`, `/api/audit-logs`) returning `200 OK` with `0` DB mutations.
- **Still Untouched**: Production Vercel (`nextpay-backend.vercel.app`), Production env vars, Cloudflare Workers, Neon `ep-still-poetry-biv81080`, TiDB `nextpay`, and TiDB `nextpay_migration_test2`. Awaiting explicit approval to commit/push final `migrate_pg_to_tidb.py` + report updates and cut over Vercel Production.
