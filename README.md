# NextPay

> **NextPay** (v2.0) is the new name of the project previously called *CreditShield AI*. The model, the API routes, the
> database and every stored record are unchanged. Only user-visible branding was renamed. See [section 21](#21-nextpay-v20).

A full-stack web application for predicting **credit card default** and analysing customers' historical financial behaviour. It is built around an existing trained scikit-learn model (Random Forest + SMOTENC) for a B.Tech CSE machine learning project.

React (Vite, Tailwind) → FastAPI → PostgreSQL, with the saved `.pkl` pipeline loaded once at startup and used for every prediction.

---

## 1. Problem statement

A bank wants to estimate, for each credit card customer, the probability that they will **default on next month's payment**. It wants to use six months of repayment status, bill amounts and payments. The model was trained on the UCI *Default of Credit Card Clients* dataset: 30,000 Taiwanese customers, about 22% of whom defaulted.

## 2. Objectives

- Serve the **existing trained model**, not a retrained or substitute one, through a secure web application.
- Make individual predictions understandable (SHAP explanations) and auditable (stored records, model version and threshold).
- Support bulk scoring, analytics, PDF reports and an audit trail, with per-user data isolation.

## 3. Features

| Page | What it does |
|---|---|
| Overview | KPIs (customers analysed, predicted defaulters, low-risk, model test accuracy), risk distribution, daily/monthly activity, recent predictions. Has a date filter. |
| Risk Assessment | 4-section form (23 inputs) → probability, class, risk band, threshold, model version and **SHAP explanation**. Every result is saved. |
| Customers | Search, filter (class, risk, probability range, date), sort, paginate, view details, delete with confirmation, export selected as CSV. **v1.1:** compare any two stored records via a search picker, with side-by-side cards, charts and difference highlighting. |
| Analytics | (A) risk analytics, (B) financial-behaviour analytics on *your* predictions, (C) **historical dataset** analytics with a correlation heatmap, clearly labelled as a separate source. **v1.1:** 7 date presets, daily/weekly/monthly trends in your time zone, previous-period comparison, input statistics, historical evaluation metrics. |
| Model Insights | Saved hold-out metrics, confusion matrix, top-12 feature importance, pipeline details, and a plain-language metric guide for the viva. **v1.1:** SHA-256 artifact integrity card and model version history. |
| Bulk Prediction | CSV template, upload with validation, valid/invalid row split, results table, CSV downloads, PDF report, upload history. **v1.1:** field-level error codes, a third download (detailed error report), success/failure rates, duration, honest progress states. |
| Reports | Individual and bulk PDF reports (ReportLab). **v1.1:** numbered sections, page numbers, repayment/bill/payment tables, SHAP table; bulk statistics and error counts. |
| Audit Logs | Append-only activity log with search, type and date filters. **v1.1:** status filter, entity type, event details dialog, more event types. |
| Settings | Model and DB health, risk bands, threshold override (with explicit confirmation), password change, about. **v1.1:** consolidated health panel where each component is checked separately. |
| Administration (Admin only, v1.1) | Application-wide totals, user accounts (activate/deactivate), system-wide audit log including System events, health and model integrity. |

The top bar has a global customer search, a working notification menu (recent activity) and a profile menu with logout. On mobile the sidebar becomes a drawer.

> **Version 1.1** added the enhancements marked above, plus Admin/User roles. They were built on top of v1.0 without changing the model, the prediction pipeline, any original API contract or the visual design. Details and verification evidence are in [section 15](#15-version-11-enhancements).

---

## 4. What the ML source files actually contain (verification results)

Before writing any application code, all four supplied files were inspected and the model was loaded and run on an invented customer. **Several facts differ from the original project brief.** The project follows the actual artifact, as the brief's own source-of-truth hierarchy requires.

| Item | Finding |
|---|---|
| Artifact | `credit_default_best_model_final.pkl`: a joblib (zlib-compressed) **dict** with keys `pipeline, best_model_name, resampling, selected_threshold, feature_names, num_cols, cat_cols, test_metrics, training_rows, training_note` |
| **Estimator** | **`RandomForestClassifier`** (160 trees, `min_samples_leaf=3`, `random_state=42`). The brief said *Extra Trees*; the artifact is **Random Forest**. |
| Pipeline | `imblearn.Pipeline`: `prep` (median impute + StandardScaler on 26 numeric; most-frequent impute + OrdinalEncoder(unknown→-1) on 9 categorical) → `smote` (SMOTENC, only active during `fit`) → `encode` (OneHotEncoder, `handle_unknown='ignore'`) → `clf` |
| Threshold | `0.5` |
| Classes | `[0, 1]`; class 1 = *default payment next month* (matches the dataset target) |
| Inputs | 35 columns = 23 raw + 12 engineered, in the exact order in `feature_names` |
| scikit-learn | Saved with **1.8.0**, so the backend pins `scikit-learn==1.8.0` (plus `imbalanced-learn`, which the pipeline needs to unpickle) |
| Feature engineering | Not inside the pipeline. `credit_default_preprocessing.py` produces output **identical** to notebook Steps 5–6 on all 30,000 rows (`pandas.testing.assert_frame_equal`). The backend imports this file unchanged. |
| Notebook vs artifact | The notebook's saved run selected *Logistic Regression*, and its tuning, threshold and evaluation cells have no outputs. The artifact is a Random Forest refit on all 30,000 rows (`training_note`). So the `.pkl` came from a different run than the uploaded notebook. |
| Metrics | `test_metrics` were measured on the notebook's 20% hold-out **before** the final refit on all rows. No untouched data remains for this exact fitted model, so ROC/PR curves, Brier score and calibration **cannot be honestly computed** and are shown as unavailable. The confusion matrix is derived arithmetically from the saved metrics and reproduces all four exactly (TN 3969, FP 704, FN 603, TP 724). |

**Verification-gate inference** (invented customer with 2-month delays in Sep and Aug, ~96% utilisation): `predict_proba` gave **0.8348 → class 1**. A customer who paid on time scored 0.2859 → class 0.

The original files are kept in `backend/original_ml_files/` (notebook and `.py`) and `backend/artifacts/` (model and dataset). Their SHA-256 checksums are in `ORIGINAL_SHA256.txt`, and a test confirms they are unchanged.

---

## 5. How a prediction works

```
Form / CSV row (23 raw inputs, validated by Pydantic)
   │
   ▼ CreditDefaultFeatureEngineer (your original preprocessing file)
       • EDUCATION 0/5/6 → 4, MARRIAGE 0 → 3
       • 12 engineered features (AVG_BILL_AMT … PAYMENT_CHANGE)
   │
   ▼ reorder to artifact.feature_names (35 columns; wrong order is rejected)
   ▼ pipeline.predict_proba(X)[:, index_of_class_1]   ← saved, fitted pipeline
   ▼ predicted_class = probability ≥ threshold        (0.5 saved; per-user override optional)
   ▼ risk_category   = Low / Medium / High bands       (display only, never changes the class)
   ▼ SHAP TreeExplainer on the fitted forest → top 8 contributions
   ▼ stored in PostgreSQL with model_version_id and threshold_used
```

**Undefined ratios.** When `BILL_AMT1 = 0`, `PAY_TO_BILL_RATIO` is NaN. That matches the notebook, and the fitted median imputer fills it.

**Unknown categories.** For example, `PAY_5 = 1` never occurs in the training data. The fitted OrdinalEncoder maps it to -1, and the OneHotEncoder ignores it. This is tested.

### Explainable AI

SHAP `TreeExplainer` runs on the fitted forest, using the pipeline's own transformed features. One-hot columns are summed back into their original input. The base value plus the contributions equals the model's probability (tested to 1e-6). The baseline is about 0.50 because SMOTENC balanced the training data. Explanations describe model behaviour, not causes.

Global feature importance is the forest's `feature_importances_` (mean decrease in impurity), summed per input.

### Threshold and risk bands

- **Decision threshold**: the artifact's `0.5` by default. In Settings a user may override it for **new** predictions. The API rejects the change unless `acknowledge: true` is sent, and the UI asks for confirmation. The change is logged, and each record stores the `threshold_used`.
- **Risk bands** (default: Low < 30% ≤ Medium < 60% ≤ High): presentation only, configurable per user.

---

## 6. Architecture

```
┌──────────────┐  JWT (Bearer)  ┌──────────────────────────────┐    SQLAlchemy    ┌─────────────┐
│ React + Vite │ ─────────────► │ FastAPI                       │ ───────────────► │ PostgreSQL  │
│ Tailwind,    │ ◄───────────── │  routes → services            │                  │ 5 tables    │
│ Recharts     │   JSON/CSV/PDF │  model_loader (once at start) │                  │ (+ Alembic) │
└──────────────┘                │  feature_engineering          │                  └─────────────┘
                                │  ReportLab, SHAP              │
                                └──────────────┬───────────────┘
                                               │ joblib.load (read-only)
                                     artifacts/credit_default_best_model_final.pkl
```

```
nextpay/
├── backend/
│   ├── app/
│   │   ├── main.py              # app, startup model load, CORS, error handler
│   │   ├── config.py database.py models.py schemas.py security.py dependencies.py
│   │   ├── ml/                  # model_loader.py, feature_engineering.py, credit_default_preprocessing.py (original)
│   │   ├── routes/              # auth, prediction, bulk_prediction, analytics, reports, system
│   │   ├── services/            # prediction, bulk, report, analytics, audit
│   │   └── utils/csv_validation.py
│   ├── artifacts/               # model .pkl, dataset .xls, model_metrics.json, dataset_summary.json
│   ├── original_ml_files/       # untouched notebook + preprocessing file + checksums
│   ├── scripts/build_artifacts.py
│   ├── alembic/  tests/  requirements.txt  .env.example  Dockerfile
├── frontend/src/{pages,components,layouts,context,hooks,services,utils,test}
├── e2e/e2e_workflow.py          # Playwright browser test + screenshots
├── sample_data/                 # synthetic customers CSV + generator
└── docker-compose.yml
```

### Database schema

| Table | Key columns |
|---|---|
| `users` | id, email (unique), full_name, password_hash (Argon2), is_active, **role** (`ADMIN`/`USER`, v1.1), **settings** (JSONB: risk bands, threshold override), created_at, updated_at |
| `model_versions` | id, model_name, model_version, artifact_filename, artifact_checksum (unique SHA-256), threshold, metadata (JSONB), created_at, **sklearn_version, last_verified_at, last_verification_status** (v1.1) |
| `predictions` | id, user_id → users, customer_reference, original_input_data (JSONB), engineered_features (JSONB), **explanation** (JSONB), default_probability, predicted_class, risk_category, threshold_used, model_version_id → model_versions, **bulk_upload_id** → bulk_uploads, created_at |
| `bulk_uploads` | id, user_id, file_name, total/valid/invalid_records, default_count, non_default_count, processing_status, **error_rows** (JSONB), **processing_ms** (v1.1), created_at |
| `audit_logs` | id, user_id, activity_type, reference_id, **entity_type, status** (`SUCCESS`/`FAILURE`, v1.1), metadata (JSONB), created_at |

The **bold** columns are small additions to the brief's schema. They are needed to store per-user settings, link bulk records, re-download invalid rows, and keep SHAP output with each prediction. Indexes cover (user_id, created_at), (user_id, risk_category) and (user_id, customer_reference).

**Model versioning.** At startup the artifact's SHA-256 is first **verified against `EXPECTED_MODEL_SHA256`** (v1.1), then registered in `model_versions` if it is new. Each prediction references that row, so historical records keep the exact model and threshold that produced them. A new model gets a new row; it never overwrites the old one.

---

## 7. Setup on Windows (no Docker needed)

**Prerequisites:** Python **3.13** (3.11+ works if a `scikit-learn==1.8.0` wheel exists for it), Node.js **22.22.2+** (required by the locked jsdom test dependency), PostgreSQL **16**.

### 7.1 PostgreSQL

1. Download the installer from <https://www.postgresql.org/download/windows/>. Note the password you set for the `postgres` user.
2. Open **SQL Shell (psql)** (press Enter for the defaults, then enter that password) and run:
   ```sql
   CREATE USER creditshield WITH PASSWORD 'creditshield';
   CREATE DATABASE creditshield OWNER creditshield;
   CREATE DATABASE creditshield_test OWNER creditshield;  -- only needed for running tests
   ```

### Automatic visitor demo sessions

The frontend opens directly into the dashboard and requests a demo session when the current browser session has no valid token. The backend creates a new USER account with its own workspace for every request; visitor accounts, predictions, uploads, analytics, watchlists, disputes and audit records remain scoped to that user. The existing `sessionStorage` token flow is unchanged. No login or registration screen is required for the public demo.

`DEMO_MODE_ENABLED` defaults to `false`. For local demonstration, set it to `true` and provide a separate random `RATE_LIMIT_HASH_SECRET` in `backend/.env`. Never configure `DEMO_USER_EMAIL`: visitor sessions do not reuse any registered, administrator or shared demo account. Administrator sign-in and the regular login and registration endpoints remain available.

## 7.2 Backend

```bat
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Edit `.env`. Set `DATABASE_URL` if your credentials differ, and set `JWT_SECRET_KEY` to the output of:
```bat
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`EXPECTED_MODEL_SHA256` is already filled in `.env.example` with the checksum of the original artifact. You can confirm the file matches it yourself:
```bat
certutil -hashfile artifacts\credit_default_best_model_final.pkl SHA256
```

Then run the migrations and start the API:
```bat
alembic upgrade head
python scripts\build_artifacts.py   :: optional - JSON files are already included
uvicorn app.main:app --reload
```

The API runs at <http://localhost:8000>, with interactive docs at <http://localhost:8000/docs>. The log should show `Model verified (ef00ea536cab) and loaded: Random Forest + SMOTENC v1.0.0`.

**Upgrading an existing installation.** Back up the database first, then run `alembic upgrade head`; the migrations add schema elements without removing existing users, predictions, uploads or audit entries.
```bat
pg_dump -U creditshield -F c -f creditshield_backup.dump creditshield
alembic upgrade head
```

The visitor-security migration adds `users.is_demo`, `users.last_activity_at`, and the `rate_limits` table. Apply it to the intended database before enabling public demo sessions. The migration is additive and does not alter existing prediction or model data.

### Deployment preparation

The intended deployment layout uses Cloudflare Pages for the frontend and Vercel Hobby for the FastAPI backend, with `backend/` as the Vercel project root. `backend/.python-version` selects Python 3.13. The existing `backend/vercel.json` includes the model artifacts, excludes tests and source-only files, and schedules the bounded cleanup endpoint daily at `0 3 * * *` UTC. Set the project root in the Vercel project settings; do not add a second Vercel configuration file.

Configure these backend environment variables in the hosting dashboard: `DATABASE_URL` (Neon pooled SQLAlchemy Psycopg URL), `JWT_SECRET_KEY`, a separate `RATE_LIMIT_HASH_SECRET`, `CRON_SECRET`, `EXPECTED_MODEL_SHA256` (the existing verified artifact checksum), `MODEL_VERSION=1.0.0`, the exact production `FRONTEND_URL`, `RATE_LIMIT_ENABLED=true`, `TRUST_PROXY_HEADERS=false`, `DEMO_RETENTION_DAYS=30`, and `DEMO_MODE_ALLOW_TEST_CLIENTS=false`. Keep `DEMO_MODE_ENABLED=false` in production until explicit deployment approval; passing tests alone does not authorize enabling public demo access. Leave `DEMO_USER_EMAIL` unset. Keep all secrets out of frontend `VITE_` variables. The cleanup endpoint requires `Authorization: Bearer <CRON_SECRET>` and the scheduled job must not be called without that secret.

Automated backend tests require `TEST_DATABASE_URL` to be explicitly set in the test process to the local `creditshield_test` PostgreSQL database (host `localhost`, `127.0.0.1`, or `::1`, user `creditshield`, with a non-empty password). There is no fallback to `DATABASE_URL`, `.env`, Neon, or a default connection string. The test configuration validates this target and copies it to `DATABASE_URL` before initializing the application engine; it aborts before schema changes if the value is missing or unsafe.

**Create the first Admin** (optional; regular users never need this):
```bat
python scripts\create_admin.py --email admin@example.com --full-name "Admin"
:: or upgrade an existing account (its password is not changed):
python scripts\create_admin.py --email you@example.com --promote-existing
```

### 7.3 Frontend (second terminal)

```bat
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. Set `DEMO_MODE_ENABLED=true` in the backend environment for local use; NextPay then creates a new isolated USER workspace and opens the dashboard directly. No registration is required for the college demonstration.

### 7.4 Docker (optional)

```bash
docker compose up --build      # frontend :5173, API :8000, PostgreSQL inside the stack
```

> The compose file passes `docker compose config` validation. It was **not built or run** during development, because the Docker daemon wasn't available in the build environment.

---

## 8. API endpoints

All endpoints except register, login, demo-session, health, the CSV template and the CRON_SECRET-protected internal cleanup route need `Authorization: Bearer <token>`. Every record endpoint returns 404 for records that belong to another user. Endpoints added in v1.1 are listed in [section 18](#18-new-and-extended-api-endpoints-v11); every endpoint below is unchanged, apart from new **optional** parameters.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | Create account; get JWT (30 min) |
| POST | `/api/auth/demo-session` | Create a unique visitor USER session and workspace |
| GET | `/api/internal/cron/demo-cleanup` | Remove abandoned workspaces; requires `Bearer <CRON_SECRET>` |
| GET | `/api/auth/me` | Current user |
| POST | `/api/auth/logout`, `/api/auth/change-password` | Log the logout event; change password |
| GET | `/api/health` | Public: model loaded, DB connected |
| GET | `/api/system/status` | Detailed health (feature count, threshold, migration, last prediction/upload) |
| GET | `/api/model/info`, `/api/model/metrics`, `/api/model/feature-importance` | Artifact details, saved metrics, importances |
| POST | `/api/predict` | Single prediction (23 inputs + optional `customer_reference`) |
| GET | `/api/predictions` | List with `search, predicted_class, risk_category, min_prob, max_prob, start, end, bulk_upload_id, sort, order, page, page_size` |
| GET | `/api/predictions/export?ids=1,2` or `?bulk_upload_id=` | CSV export |
| GET / DELETE | `/api/predictions/{id}` | Detail / delete |
| POST | `/api/predictions/{id}/explain` | Compute SHAP for a bulk record on demand |
| GET | `/api/predict/bulk/template` | CSV template |
| POST | `/api/predict/bulk` | Upload a CSV (multipart `file`) |
| GET | `/api/bulk-uploads`, `/api/bulk-uploads/{id}`, `/api/bulk-uploads/{id}/errors.csv` | History, detail, invalid rows |
| GET | `/api/analytics/summary`, `/risk-distribution`, `/trends`, `/financial-behaviour` (`start`, `end`), `/historical` | Analytics |
| GET | `/api/reports/customer/{id}`, `/api/reports/bulk/{id}` | PDF |
| GET | `/api/audit-logs` | `search, activity_type, start, end, page` |
| GET / PUT | `/api/settings`, `/api/settings/risk-bands`, `/api/settings/threshold` | Settings |

## 9. Bulk CSV format

Header: `customer_reference` (optional) followed by the 23 inputs:

```
customer_reference,LIMIT_BAL,SEX,EDUCATION,MARRIAGE,AGE,PAY_0,PAY_2,PAY_3,PAY_4,PAY_5,PAY_6,BILL_AMT1,...,BILL_AMT6,PAY_AMT1,...,PAY_AMT6
```

| Column | Allowed values |
|---|---|
| LIMIT_BAL | integer 1 – 10,000,000 |
| SEX | 1 = male, 2 = female |
| EDUCATION | 1 graduate school, 2 university, 3 high school, 4 others (0/5/6 accepted and merged into 4) |
| MARRIAGE | 1 married, 2 single, 3 others (0 accepted and merged into 3) |
| AGE | 18 – 100 |
| PAY_0, PAY_2…PAY_6 | -2 no consumption, -1 paid in full, 0 revolving, 1–8 months delayed |
| BILL_AMT1–6 | integer, may be negative (credit balance) |
| PAY_AMT1–6 | integer ≥ 0 |

`ID` and the target column are **rejected**. Limits: 5 MB, 5,000 rows, processed in batches of 500 in one transaction. `sample_data/sample_unseen_customers.csv` contains 40 **synthetic** customers plus 3 deliberately invalid rows. They are invented values, not dataset rows.

## 10. PDF reports

- **Customer report (v1.1):**
  1. prediction summary (probability, class, risk, threshold used, model version and checksum, timestamp in your time zone, source);
  2. interpretation;
  3. customer and credit information;
  4. 6-month repayment history in plain words, plus delay indicators;
  5. monthly bills vs payments;
  6. outstanding-bill summary;
  7. payment summary;
  8. SHAP explanation table (or a note that none is stored).

  It also includes a disclaimer, and "Page X of Y" on every page.
- **Bulk report (v1.1):**
  - upload summary (rows, success/failure %, default counts, model version, threshold, processing duration);
  - risk distribution;
  - summary statistics;
  - validation errors by code;
  - a record table with its header repeated on each page.

  Uploads over 200 rows list the 200 highest-probability records and point to the results CSV, so the PDF stays small.

---

## 11. Testing

All results below were actually run.

| Suite | Command | Result |
|---|---|---|
| Backend (pytest, real PostgreSQL `creditshield_test`) | `cd backend && pytest` | **187 passed** (51 original + 86 for v1.1 + 24 for v1.2 + 26 for NextPay v2.0) |
| Frontend (Vitest + React Testing Library) | `cd frontend && npm test` | **60 passed** (14 original + 13 for v1.1 + 19 for v1.2 + 14 for NextPay v2.0) |
| End-to-end (Playwright, both servers running, on a **copy** of the database) | `python e2e\e2e_workflow.py` | **29/29 workflow steps passed** (v2.0), plus a mobile-drawer check; no browser errors, no server tracebacks |
| Prediction consistency (read-only) | `python scripts\verify_prediction_consistency.py` | **41/41 stored predictions reproduced**, largest difference 2.2e-16 |

The 51 original backend tests and the 14 original frontend tests still pass from their **unmodified** files. v1.1 test coverage is listed in [section 19](#19-verification-evidence-v11).

**ML tests cover:**
- the artifact loads, with the right type, steps, classes and threshold;
- the sklearn version matches;
- checksums prove the model, notebook, preprocessing file and dataset are unchanged;
- feature engineering equals the notebook code on all 30,000 rows;
- feature names and order are correct;
- single and multiple customers can be predicted, and probabilities stay in [0, 1];
- NaN ratios don't crash;
- unknown categories are handled;
- wrong column order is rejected;
- a missing artifact gives a clear error;
- SHAP additivity holds;
- the metrics JSON is consistent with the artifact.

**Backend tests cover:**
- auth, Argon2 hashing, and expired or invalid JWTs;
- 422 validation;
- persistence, filters, sorting and pagination;
- **user isolation** across records, reports, exports, analytics and bulk uploads;
- deletion and CSV export;
- bulk valid and invalid splits, plus file-level errors (415, 413, 422);
- bulk results match single-prediction results;
- PDFs;
- analytics totals;
- risk bands vs. threshold behaviour;
- audit logs (no secrets or financial values logged);
- 503 when the model is unavailable;
- DB indexes and foreign keys.

The e2e script writes screenshots to `e2e/screenshots/`.

## 12. Common errors

| Symptom | Fix |
|---|---|
| `ModuleNotFoundError: imblearn` when the model loads | `pip install -r requirements.txt` inside the venv. The pipeline object is an imblearn Pipeline. |
| `InconsistentVersionWarning` / odd predictions | You are not on scikit-learn 1.8.0. Use the pinned requirements in a venv. |
| `/api/health` shows `model_loaded: false` | Check `MODEL_PATH` in `.env` and that the `.pkl` exists. Prediction stays disabled (503); the app never substitutes another model. |
| `connection refused` on port 5432 | Start the PostgreSQL service (`services.msc` → postgresql-x64-16). |
| `relation "users" does not exist` | Run `alembic upgrade head`. |
| Frontend says it "cannot reach the API" | Start uvicorn on :8000, or set `VITE_API_URL` in `frontend/.env`. |
| CORS error | `FRONTEND_URL` in `backend/.env` must match the frontend origin exactly. |
| Health shows **Artifact integrity: Failed**, predictions return 503 | The `.pkl` doesn't match `EXPECTED_MODEL_SHA256`. Restore the original artifact (compare with `certutil -hashfile … SHA256`). Change the setting only when deliberately deploying a new, verified artifact, and give it a new `MODEL_VERSION`. |
| Log says `EXPECTED_MODEL_SHA256 is not set` | Copy the line from `.env.example` into `.env`. The model is never loaded unverified. |
| `MODEL_VERSION 1.0.0 is already registered for a different artifact` | A new artifact needs a new `MODEL_VERSION` in `.env`, so history stays unambiguous. |
| `Unknown time zone '…'` (422) | The browser sent a zone PostgreSQL doesn't know. Legacy names such as `Asia/Calcutta` are mapped automatically; for anything else, pass an IANA name such as `Asia/Kolkata`. |
| Administration isn't in the sidebar | Only ADMIN accounts see it. Run `scripts\create_admin.py` (section 7.2). |
| `e2e_workflow.py`: "No browser found" | Run `python -m playwright install chromium`, or set `E2E_BROWSER_PATH` to your Chrome/Edge `.exe`. |

## 13. Security notes and limitations

**Implemented:**
- Argon2 password hashing and HS256 JWTs with expiry;
- backend-enforced record ownership (404 for other users' records);
- Pydantic validation, plus file type, size and row limits;
- CORS restricted to the configured origin;
- secrets kept in `.env`;
- parameterised SQL through SQLAlchemy;
- generic 500 responses with no stack traces;
- audit logs that never contain passwords, tokens or raw financial inputs (v1.1 also strips secret-looking metadata keys automatically);
- **v1.1:** role-based access control with Admin and User roles, checked on the server for every `/api/admin/*` call (403/401); Admins can be created only with the command-line script;
- **v1.1:** SHA-256 verification of the model artifact **before** it is unpickled; a mismatch means no model is loaded and predictions return 503.
- **Public demo preparation:** each visitor receives a separate account and workspace; prediction and bulk-prediction rate limits use committed PostgreSQL UPSERT counters and HMAC-pseudonymous IP buckets; abandoned visitor cleanup is bounded and protected by a cron secret.

**Limitations (local prototype, not production-hardened):**
- Logout is client-side: tokens are stateless and stay valid until expiry, with no revocation list.
- HTTPS is provided by the hosting platform; there is no account lockout or refresh token.
- The token is kept in `sessionStorage`.
- Risk bands are per user. The model registry is global.
- Some analytics (histogram, behaviour buckets) are computed in Python. Totals, trends and input statistics use SQL. That's fine at student scale, but large tables would need all-SQL aggregation.
- Bulk processing is synchronous (one request), so there are no live progress percentages after the upload finishes.
- Admins see only **aggregates** of other users' activity. There is no impersonation or record-level Admin access, by design.
- Model drift is **not** monitored.
- The model was refit on all 30,000 rows, so there is **no untouched data to evaluate this exact artifact**. Displayed metrics are from the earlier hold-out evaluation. ROC/PR curves, Brier score and calibration need the notebook's hold-out probabilities, which weren't saved.
- The model was trained on 2005 Taiwanese data. Predictions for other populations or periods may not be reliable.

## 14. Future improvements

- Re-run the notebook end to end and save hold-out probabilities in a new artifact version, to enable ROC/PR curves and a calibration diagram.
- Rate-limit monitoring and operational dashboards.
- A background job queue for very large bulk files.
- A fairness review of how much the model relies on SEX, AGE and MARRIAGE.
- Drift monitoring (comparing input distributions of new predictions with the training data).
- Token revocation so that deactivation also invalidates tokens cryptographically (today the database check does this).

---

## 15. Version 1.1 enhancements

All v1.1 work was added on top of v1.0. **Not changed:** the `.pkl`, the preprocessing and feature-engineering code, the model loader, the prediction service, `POST /api/predict`, the original migration, the stylesheet, the UI and chart components, and the Vite config. Each of these is byte-identical to v1.0 (section 19).

**Customer comparison.**
- Pick any two of your stored records with a search picker.
- `GET /api/predictions/compare?ids=a,b` returns them from storage; **no new prediction is made**.
- The page shows:
  - customer, financial, repayment and prediction information side by side;
  - charts of probability, repayment status and bills vs payments;
  - a field table that highlights every difference.
- Repeated references are labelled "record 2 of 3".
- Ownership is checked on the server (404 otherwise), and each comparison is audited with record IDs only.

**Advanced analytics and date filters.**
- Presets: Today, Last 7/30/90 days, This month, Previous month, plus a custom range.
- Daily, weekly (starting Monday) and monthly trends.
- Default and no-default percentages, and comparison with the **previous equal-length period**.
- Input statistics (count, mean, median, min, max), computed in SQL.
- The application tabs carry an "Application predictions" label; the historical tab is marked as historical data and now also shows the evaluation metrics.

**Time zones (bug fix).**
- Timestamps are stored in UTC. The browser sends its IANA zone with every request (default `Asia/Kolkata`).
- Day, week and month boundaries are computed in that zone, so a prediction at 00:30 IST counts on the correct day.
- Legacy names such as `Asia/Calcutta`, which Chrome reports for India, are mapped to their current names.

**Bulk validation and error reports.**
- The same rules as v1.0, now reported per **field** with a code: `MISSING_VALUE`, `INVALID_TYPE`, `NOT_INTEGER`, `INVALID_CATEGORY`, `OUT_OF_RANGE`, `INVALID_REFERENCE`.
- New file-level checks for duplicate columns and case mismatches.
- Three separate downloads: valid results, invalid original rows, and the detailed error report.
- The summary shows status, success and failure rate, and duration.
- Progress states are honest (Uploading → Processing → Completed), with no fake percentages.
- Limits are tested at their exact boundaries.

**Model version history and SHA-256 verification.**
- At startup the artifact is hashed and compared with `EXPECTED_MODEL_SHA256` **before** unpickling. On a mismatch, missing file or missing setting:
  - the model is not loaded, and prediction returns 503;
  - history, reports and analytics keep working;
  - a `MODEL_CHECKSUM_FAILED` system event is logged.
- `GET /api/model/integrity` re-checks the file on demand; a file replaced after startup disables prediction.
- Version history records the sklearn version and the last verification time and status.
- A new artifact can't reuse an existing version label.

**Expanded audit logs.**
- New events: comparison, bulk start and completion/rejection, report download, model verification, checksum failure, Admin provisioning, user activation/deactivation, and denied Admin access.
- Each event has an entity type and a success/failure status; the UI adds a status filter and a details dialog.
- Users see only their own events. Admins see everything, with user-less events labelled **System**.

**Health monitoring.** These components are each checked on their own:

| Component | Check |
|---|---|
| Backend API | the API answered the request |
| PostgreSQL | `SELECT 1` succeeds |
| ML model | a verified model is loaded |
| Model artifact | the file exists |
| Artifact integrity | the file is re-hashed |
| Prediction service | a **test inference on a fixed synthetic customer** runs; it writes nothing to the database |

The panel also shows the active version, threshold, last prediction, totals, last verification, migration revision, and that drift is *not monitored*. A database outage shows as Disconnected while the model and inference still show as healthy.

## 16. Roles: Admin and User

| | USER | ADMIN |
|---|---|---|
| Predictions, customers, comparison, analytics, bulk, reports (own data) | ✅ | ✅ (own data) |
| Own audit log | ✅ | ✅ |
| Application-wide totals, all-user health figures | ❌ 403 | ✅ aggregates only |
| User list, activate/deactivate accounts | ❌ 403 | ✅ (not self, not the last active Admin) |
| System-wide audit log, System events | ❌ 403 | ✅ |
| Other users' customer records or reports | ❌ 404 | ❌ 404 |
| Change roles, replace or modify the model | ❌ | ❌ (no endpoint exists) |

- **Enforcement:** `require_admin` in `app/dependencies.py` is attached to the whole `/api/admin` router. The role is read from the database on every request, so deactivation and promotion take effect immediately.
- **Registration:** public registration always creates `USER` and ignores any `role` field.
- **Admin provisioning:** `scripts/create_admin.py` needs direct database access. It reads the password from a hidden prompt (minimum 12 characters), with no command-line password option and no hardcoded credentials, and records `ADMIN_PROVISIONED`.

## 17. Database migration (v1.1)

`alembic/versions/b7c1e2d4a9f0_enhancements_rbac_audit_integrity.py` is the only new migration, and it only adds:

| Table | New column | Existing rows receive |
|---|---|---|
| users | `role` (check: ADMIN/USER) | `USER` |
| audit_logs | `entity_type`, `status` (check: SUCCESS/FAILURE) | entity type derived from the event type; `SUCCESS` (`FAILURE` for failed logins) |
| model_versions | `sklearn_version`, `last_verified_at`, `last_verification_status` | sklearn version copied from the existing metadata |
| bulk_uploads | `processing_ms` | NULL ("not recorded") |

No tables, rows, relationships or indexes are dropped or changed. `alembic downgrade -1` removes only these columns. The migration was tested on a copy (upgrade → downgrade → upgrade) before it was applied, and the original rows were verified unchanged by fingerprint.

## 18. New and extended API endpoints (v1.1)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/predictions/compare?ids=a,b` | user (own records) | Side-by-side comparison of two stored records; 422 unless exactly two distinct IDs, 404 if either is missing or not yours |
| GET | `/api/analytics/period-comparison` | user | Range totals and rates vs the previous equal-length range |
| GET | `/api/analytics/input-statistics` | user | count/mean/median/min/max of stored inputs |
| GET | `/api/bulk-uploads/{id}/error-report.csv` | user (own upload) | One line per invalid field: `row_number, customer_reference, field, error_code, description, submitted_value` |
| GET | `/api/model/versions` | user | Version history and verification status (works when the model isn't loaded) |
| GET | `/api/model/integrity` | user | Re-hash the artifact now: status, expected and actual checksum, verified time |
| GET | `/api/system/health` | user | Consolidated health (Admins also get all-user totals) |
| GET | `/api/admin/overview` | **admin** | Application-wide aggregates, users, uploads, model status |
| GET | `/api/admin/users` | **admin** | Accounts (no password data) |
| PATCH | `/api/admin/users/{id}/status` | **admin** | `{"is_active": false}`; 409 for yourself or the last active Admin |
| GET | `/api/admin/audit-logs` | **admin** | All events; `user_id`, `system_only`, `status`, `entity_type`, `search`, dates |

**New optional parameters on existing endpoints:**

| Parameter | Endpoints |
|---|---|
| `tz` | analytics, `/api/predictions`, `/api/audit-logs`, reports |
| `preset` | analytics |
| `granularity=day\|week\|month` | `/api/analytics/trends` |
| `status`, `entity_type` | `/api/audit-logs` |

**Response changes on existing endpoints (additive only):**

| Endpoint | New fields |
|---|---|
| `/api/health` | `components`, `drift_monitoring` |
| bulk upload responses | `processing_ms`, `success_rate`, `failure_rate`; error rows gain `field_errors` |
| `/api/auth/me` | `role` |
| `/api/audit-logs` | `entity_type`, `status`, `actor`, `user_id` |

**Errors:** 401 = not logged in or session expired; 403 = Admin role required; 404 = not found or not yours; 409 = Admin safety rule; 413/415/422 = upload or validation problems; 503 = model unavailable or failed integrity check.

An automated comparison of the v1.0 and v1.1 OpenAPI specifications found that all **32 original operations, their parameters and their response fields are still present**, with no new required parameters; 11 operations were added.

## 19. Verification evidence (v1.1)

All of the following was actually run:

| Claim | Evidence |
|---|---|
| Model and pipeline untouched | `.pkl`, dataset, notebook, `credit_default_preprocessing.py`, `feature_engineering.py`, `model_loader.py`, `prediction_service.py` are byte-identical to v1.0 |
| Predictions unchanged | `verify_prediction_consistency.py`: 41/41 stored predictions reproduced (max difference 2.2e-16) in a read-only transaction; the reference customer still gives 0.83479 |
| Styling unchanged | `index.css`, `ui.jsx`, `charts.jsx`, `vite.config.js` byte-identical; no new frontend dependencies |
| Database preserved | Fingerprints of all original users, predictions, uploads, audit entries and model versions are identical before and after migration |
| API compatible | OpenAPI comparison: 0 removed operations, parameters or fields |
| Original tests | 51 backend + 14 frontend tests pass from unmodified files |

**v1.1 tests cover:**
- **Comparison:** valid pair, stored values, repeated references, ownership, missing records, audit content.
- **Analytics:** every preset, IST midnight boundaries, exact day edges, daily/weekly/monthly buckets, previous period, input statistics, separation of the historical and application sources, legacy zone names.
- **Bulk:** multiple field errors per row, original row numbers, column-name errors, all three downloads, 5,000/5,001 rows, 5 MB/5 MB+1 byte, a 2,500-row upload matching single predictions, a legacy upload's errors re-checked.
- **Integrity:**
  - correct, wrong and missing checksum, and missing file;
  - a tampered file is **never unpickled**;
  - a file replaced at runtime disables prediction;
  - 503 for predictions while history and reports keep working;
  - verification time recorded, and version-label clashes rejected.
- **Roles:** registration can't create an Admin, 403/401 on every Admin route, Admin can't read customer records, deactivation takes effect at once, last-Admin rule, provisioning rules.
- **Audit:** entity type and status, full event coverage, local-time filters, isolation, Admin and System visibility, secret stripping.
- **PDFs:** every section with real values, page numbers, no-explanation case, empty upload, a 1,200-row upload, ownership.
- **Health:** each component on its own, partial failures (database down, model not loaded, inference error, integrity failure), the test inference writing nothing.

**Browser workflow:**
1. create a test USER through the registration API;
2. open NextPay directly and verify a new isolated demo workspace opens the dashboard without a login screen;
3. make 2 real predictions;
4. check they are stored in PostgreSQL;
5. view customer history;
6. compare the two customers;
7. apply date presets;
8. upload a valid CSV;
9. upload a CSV with invalid rows;
10. download the reports;
11. download a customer PDF;
12. download a bulk PDF;
13. review audit events;
14. check integrity;
15. review health;
16. confirm a second user cannot see the first user's data;
17. authenticate as Admin through the separate administrator sign-in route;
18. review the application-wide overview;
19. review the system audit log;
20. review the user list;
21. confirm a regular user gets 403 on Admin endpoints;
22–29. verify NextPay branding, financial analytics, watchlist, anomaly monitoring, portfolio insights, dark mode and mobile navigation.

Run it against a copy of your database:
```bat
createdb -U postgres -O creditshield -T creditshield creditshield_e2e
:: start the backend with DATABASE_URL pointing at creditshield_e2e, and the frontend, then:
set E2E_DB=postgresql://creditshield:creditshield@localhost:5432/creditshield_e2e
python e2e\e2e_workflow.py
```

---

## 20. Version 1.2 features

v1.2 adds the features below on top of v1.1. **Not modified** (verified by checksum):
- the model `.pkl`;
- `credit_default_preprocessing.py`, `feature_engineering.py`, `model_loader.py`, `prediction_service.py`;
- the notebook and `original_ml_files/`;
- the shared styles (`index.css`, `ui.jsx`, `charts.jsx`).

The 41 stored predictions still re-score exactly (largest difference 1.1e-16).

| Feature | Where | How it works |
|---|---|---|
| Risk Improvement Suggestions | Risk Assessment (under the result), customer page, risk summary PDF | Rule-based observations of the stored inputs (`app/services/suggestion_service.py`); labelled as separate from the model's SHAP explanation and with no guarantee |
| What-if Risk Simulator | Sidebar "What-if Simulator"; "Simulate changes" on a customer | `POST /api/predict/simulate` calls the **same** `predict_rows` function as `/api/predict` and stores **nothing**; results are labelled "Simulated (not saved)" |
| Actual Outcome Tracking | Customer page; summary on Analytics | New `prediction_outcomes` table; Pending / Actually defaulted / Paid successfully; accuracy is computed on verified records only |
| Prediction History Timeline | Customer page | All of your records with the same customer reference, oldest first, with a probability line chart; customers and users are never mixed |
| Customer Risk Summary PDF | "Download Customer Risk Summary" on a customer page; "Risk summary" on Reports | Sections A–F: customer, prediction, SHAP explanation, suggestions, history, actual outcome |
| Show/hide password | Administrator sign-in | Eye icon toggles the input type only; login logic unchanged |
| CSV preview before upload | Bulk Prediction | `POST /api/predict/bulk/preview` runs the same checks as the real upload, shows file name, rows, columns and the first 10 rows, with Cancel Upload / Confirm and Run Prediction |
| Field explanations | Risk Assessment | Plain-English help with an example for all 23 inputs; names, order, types and validation unchanged |
| About Model Evaluation Metrics | Model Insights | Explains that the metrics are historical, not live accuracy; values unchanged |
| Empty states | Overview, Analytics | "No prediction data available yet." when an account has no records; no 0% figures or blank charts |
| Threshold explanation | Settings | Current value, and the effect of lowering or raising it; the model and probabilities are not affected |
| Latest prediction per customer | Customers | Default view shows each customer's newest prediction (date, probability, risk, outcome, number of predictions); "All records" restores the full list |
| Blue sign-in theme | Administrator sign-in only | Scoped classes on the pre-login layout; no global CSS or shared component changed |

**Notes:**
- **Threshold vs risk bands.** The threshold decides the predicted *outcome* (default / no default). The Low/Medium/High bands are separate display groupings, set in Settings.
- **Simulations** use your current threshold and risk bands. The original card shows the values stored when the prediction was made.
- **Who records outcomes.** Only the record's owner can record its actual outcome (Admins can't see other users' records). Outcomes are entered manually and are not verified against bank data.
- **Suggestion rules** (thresholds are in `suggestion_service.py`):

  | Rule | Fires when |
  |---|---|
  | Repayment delays | any month is late |
  | High utilisation | the September bill is at least 80% of the limit |
  | Low payments | under 10% of the 6-month billed amount was paid |
  | No payment in the latest month | a September bill with no September payment |
  | Rising balance | the bill rose in each of the last 3 months |

- **Bug fixed in v1.2.** In the original bulk upload, row numbers after a blank line were off by one. Bulk uploads and the preview now report the physical line in your file (tested).

**Database migration `c3d5f7a9b1e2` (additive).** It adds one table, `prediction_outcomes`: `id`, `prediction_id` (foreign key to `predictions`, unique, cascade delete), `outcome` (checked: PENDING/DEFAULTED/PAID), `note`, `updated_by`, `created_at`, `updated_at`. No existing table or row changes. It was tested with upgrade → downgrade → upgrade on a copy, and the dev data fingerprints are unchanged.

**New endpoints (all require login and enforce ownership; 404 for other users' records):**

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/predictions/{id}/suggestions` | Rule-based suggestions |
| GET | `/api/predictions/{id}/history` | Same-reference records, oldest first, with actual outcomes |
| GET / PUT | `/api/predictions/{id}/outcome` | Read or record the actual outcome (`{"outcome": "PENDING"\|"DEFAULTED"\|"PAID", "note": "..."}`) |
| GET | `/api/analytics/outcomes` | Verified, correct, incorrect, defaults, payments, pending, and verified-only accuracy; same date parameters as the other analytics endpoints |
| POST | `/api/predict/simulate` | `{"prediction_id": 7, "inputs": {…23 inputs…}}`; nothing stored; 503 if the model is unavailable |
| POST | `/api/predict/bulk/preview` | Multipart `file`; checks only, nothing predicted |
| GET | `/api/reports/customer/{id}/summary` | Customer Risk Summary PDF |

`GET /api/predictions` also accepts a new optional `latest_only=true`. The default behaviour is unchanged.

---

*Disclaimer: every prediction is an estimate generated by a machine learning model. It should not be treated as a guarantee or used as the sole basis for financial decisions.*


---

## 21. NextPay (v2.0)

### 21.1 Rebrand
User-visible names changed from *CreditShield AI* to **NextPay**: sidebar logo and name, administrator sign-in page, browser title
and favicon, PDF report headers/footers/metadata, download file names (`nextpay_*.pdf`, `nextpay_predictions.csv`,
`nextpay_bulk_template.csv`), API docs title (`NextPay API`), app settings (`APP_NAME`), package name and this README.

**Deliberately not renamed** (renaming would break existing installs or data): the PostgreSQL database/user `creditshield`,
API routes, ML artifact file names, database tables, environment variable names, logger names inside the protected ML files,
the browser session-token key, and historical audit records (they keep whatever they recorded at the time).

### 21.2 Financial analytics (rule-based, no new ML)
All seven features read the six stored monthly statements of each prediction record. They never call the model, never
write to `predictions`, and every threshold lives in one file: `backend/app/services/financial_config.py`.

| Feature | Where | Service file |
|---|---|---|
| Customer Financial Health | Customer page → *Financial Health* tab | `financial_service.py` |
| Payment Behaviour Trend | Customer page → *Payment Trends* tab | `repayment_service.py` |
| Credit Utilization | Customer page → *Credit Utilization* tab | `financial_service.py` |
| Behaviour Profiling | Customer page → *Behaviour Profile* tab | `profiling_service.py` |
| Anomaly Monitor | Sidebar → *Anomaly Monitor* (and per customer on the Behaviour Profile tab) | `anomaly_service.py` |
| Customer Watchlist | Bookmark button on the customer page; sidebar → *Watchlist* | `watchlist_service.py` |
| Portfolio Insights | Sidebar → *Portfolio Insights* | `portfolio_service.py` |

**Financial accuracy rules**
- Months are always shown chronologically: April → September (`BILL_AMT6/PAY_6` = April … `BILL_AMT1/PAY_0` = September), labelled as historical 2005 UCI statement data.
- Only status **-1** counts as a *documented on-time* payment. 0 (revolving credit) and -2 (no consumption) count as "no delay" but **not** as on time. Missing values are "unknown".
- Negative bills are credit balances, shown as 0% utilisation, never as debt.
- Utilisation = max(latest bill, 0) ÷ credit limit. A missing or zero limit gives **N/A** (no division by zero).
- Amounts are NT$. Missing values show **N/A**.

**Profiles** (exactly one repayment profile + optional tags): Consistent Payer (0 delays, ≥4 documented on-time months),
Occasional Late Payer (1–2 delayed months), Repeated Late Payer (3+), Insufficient Data (no delays but fewer than 4
documented on-time months). Tags: High Credit Utilization (>80%), Variable Payment Behaviour (payment coefficient of
variation > 1.0, mean ≥ NT$ 1,000).

**Anomaly rules** (month-on-month, the customer's own records only; *not* fraud detection). The table below gives the
trigger for each rule and the next severity level up.
| Type | Trigger | Severity |
|---|---|---|
| Unusual bill increase | ≥150% and ≥NT$ 10,000 | Needs Review; ≥300% → Significant Change |
| Unusual payment decrease | ≥90% drop from ≥NT$ 10,000 | Needs Review |
| Zero payment with positive bill | in ≥3 months | Information; 4+ months → Needs Review |
| Repeated payment delays | delays in ≥3 months | Needs Review; ≥5 → Significant Change |
| Large bill fluctuation | bill CV ≥0.75, mean ≥NT$ 10,000 | Information |

On the 30,000-row UCI dataset these rules flag 36% of customers (bill increase 14%, payment decrease 13%, repeated
delays 12%, fluctuation 6%, zero payment 5%). The thresholds are illustrative; change them in `financial_config.py`.
Review status (*Reviewed / Not reviewed*) is saved per user in `anomaly_reviews`.

**Portfolio** counts each customer reference **once**, using its latest stored prediction, and only the signed-in user's records.
What-if simulations are never stored, so they can never be counted. Filters: risk category, behaviour profile/tag, utilisation band, delay category.

### 21.3 New API endpoints (all require login; other users' records return 404)
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/predictions/{id}/financial-analysis` | Health, utilisation, trend, profile, anomalies, watchlist state |
| GET | `/api/financial/anomalies?type=&severity=&review=` | Anomaly monitor over your latest record per customer |
| PUT | `/api/financial/anomalies/review` | `{prediction_id, anomaly_key, reviewed}` |
| GET | `/api/financial/portfolio?risk_category=&profile=&band=&delay_category=` | Portfolio insights |
| GET / POST | `/api/watchlist` | List / add `{customer_reference}` (adding twice returns 200, no duplicate) |
| DELETE | `/api/watchlist/{customer_reference}` | Remove |

New audit event types: `WATCHLIST_ADDED`, `WATCHLIST_REMOVED`, `ANOMALY_REVIEWED` (logged only when the status actually changes).

### 21.4 Database migration
`d5e7a9c1b3f4_watchlist_and_anomaly_reviews` (revises `c3d5f7a9b1e2`) only **adds** two tables:
`watchlist_entries` (unique per user + customer reference) and `anomaly_reviews` (unique per user + prediction + anomaly key).
It was tested upgrade → downgrade → upgrade on a copy of the database; row fingerprints of all existing tables were identical before and after.

### 21.5 Light / dark theme
A sun/moon button in the header switches theme. The choice is stored in `localStorage` (`nextpay_theme`); light is the
default. All colours are CSS variables in `frontend/src/index.css` (`html.dark` overrides them): background `#0F172A`,
sidebar `#111827`, cards `#1E293B`, primary `#3B82F6`, text `#F8FAFC`, secondary text `#CBD5E1`, borders `#334155`.
Charts use the same variables, so they switch with the theme. The class is applied only while the signed-in app is open,
so the administrator sign-in page always keeps its blue theme.

### 21.6 Administrator sign-in design ("Modern FinTech Blue")
Styled only by `frontend/src/pages/auth.css`. Every selector starts with `.np-auth` and every colour is fixed (a test checks this),
so nothing leaks into the app. The design has a white card (16px radius, thin `#BFDBFE` border, soft blue shadow), the NextPay payment logo,
44px rounded inputs with a blue focus ring, and a `#2563EB` button with hover, pressed, disabled and loading states. The show/hide
password toggle is kept, and the layout is responsive below 480px.

### 21.7 Upgrading an existing install (Windows CMD)
```bat
:: 1. back up the database first
pg_dump -U creditshield -F c -f creditshield_backup_before_nextpay.dump creditshield

:: 2. copy your existing backend\.env into the new folder (it is never shipped in the zip)
copy C:\path\to\old\creditshield-ai\backend\.env C:\path\to\nextpay\backend\.env

:: 3. backend
cd C:\path\to\nextpay\backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000

:: 4. frontend (second terminal)
cd C:\path\to\nextpay\frontend
npm install
npm run dev
```
Open http://localhost:5173.

### 21.8 Limitations
- The profiles, utilisation bands and anomaly thresholds are simple, illustrative rules, not banking standards. They describe historical statements and do not predict behaviour.
- "Latest record per customer" relies on customer references being used consistently.
- Portfolio Insights computes on request in Python. This is fine for thousands of records but not tuned for millions.
- Theme preference is per browser, not per account.

---

## 22. Stakeholder Identification and Analysis: Customer Credit Data Dispute Officer

### 22.1 Stakeholder Profile: Customer Credit Data Dispute Officer
The **Customer Credit Data Dispute Officer** is an operational stakeholder introduced in NextPay to ensure credit data integrity, accountability, and customer transparency.

- **Who is this stakeholder?**
  A Customer Credit Data Dispute Officer investigates, documents, and adjudicates customer grievances regarding potentially erroneous or disputed credit card financial information before, during, or after automated credit risk modeling.
- **Operational Context:**
  NextPay analyses customer financial history to forecast credit default probability using machine learning. However, automated algorithms presuppose that underlying historical financial inputs (e.g., credit limits, monthly billing amounts, repayment status delays, and settled payments) are factually accurate. When a cardholder reports a discrepancy—such as an uncredited payment or an inflated billing statement—the Dispute Officer serves as the human-in-the-loop investigator examining the claim.
- **Core Responsibilities:**
  1. **Receive and Log Disputed Information:** Record customer complaints regarding financial fields, capturing original stored figures against customer-reported values and descriptive justifications.
  2. **Categorize Grievances:** Classify discrepancies into standard operational dispute categories (*Incorrect Bill Amount*, *Incorrect Payment Amount*, *Incorrect Repayment Status*, *Incorrect Credit Limit*, or *Other Financial Data Discrepancy*).
  3. **Conduct Impartial Investigations:** Review customer historical statements, examine proof/documentation, and enter time-stamped investigation notes.
  4. **Manage Resolution Lifecycle:** Transition dispute states across formal operational milestones: `Received` → `Under Review` → `Resolved` or `Rejected`.
  5. **Record Verified Corrections:** For substantiated disputes, document audited *verified correction values* without automatically overwriting raw machine learning training inputs.

### 22.2 Why this Stakeholder is Critical to NextPay
1. **Bridging Automated ML and Data Integrity:**
   Credit risk prediction models (e.g., Random Forest classifiers) produce inference outputs strictly reflecting provided tabular inputs. If an erroneous statement balance or spurious payment delay is recorded, the model calculates an artificially inflated default probability. The Dispute Officer guarantees an operational audit trail where disputed data points are isolated, investigated, and verified.
2. **Regulatory & Compliance Alignment:**
   Fair lending principles and consumer credit compliance regulations mandate that credit institutions maintain a transparent dispute resolution mechanism. The Dispute Tracker provides institutional accountability and audit readiness.
3. **Auditability Without Data Corruption:**
   By logging disputes in an independent, relational audit structure (`customer_data_disputes`), NextPay maintains immutable historical records while allowing verified corrections to be reviewed by credit risk underwriters.

### 22.3 Distinction from Administrator and General User Roles
NextPay maintains an intuitive unified role architecture:
- **System Administrator (`ADMIN`):** Focuses on platform health, system audits, user management, and configuration thresholds.
- **Credit Risk Analyst / General User (`USER`):** Executes single and bulk risk assessments, performs what-if simulations, and monitors portfolio performance.
- **Customer Credit Data Dispute Officer (Operational Responsibility):** Rather than forcing an artificial login barrier, any authenticated operational user or administrator in NextPay can act in the capacity of a Dispute Officer. All investigations, status changes, and verified corrections are permanently bound to the reviewer's authenticated user identity (`reviewed_by` and audit log trails).

---

### 22.4 Credit Data Dispute & Correction Tracker Feature
The **Credit Data Dispute & Correction Tracker** is accessible via the main navigation sidebar (**Customers → Dispute Tracker**) and directly on individual customer profiles (**Customer Details → Customer Data Disputes**).

#### A. Dispute Management Dashboard (`/disputes`)
- **Metric Cards:** Real-time counts computed directly from database queries:
  - *Total Disputes* (Indigo badge)
  - *Received* (Blue: awaiting initial review)
  - *Under Review* (Orange: active investigation)
  - *Resolved* (Green: discrepancy verified and resolved)
  - *Rejected* (Red: dispute examined and dismissed)
- **Search & Multi-Filter Toolbar:**
  - Real-time search across Customer ID and Dispute ID.
  - Category filter dropdown.
  - Status filter dropdown.
  - Reset filters button.
- **Dispute Records Table:** Displays Dispute ID, Customer ID, Disputed Field, Original Value, Reported Value, Submitted Date, Status, and Action.

#### B. Raise Data Dispute Workflow
- Triggered via the **Raise Data Dispute** button on the dashboard or directly from any Customer Details view.
- Fields:
  1. *Customer ID*: Selection dropdown of active customer references in the database.
  2. *Disputed Financial Field*: Selection from the 19 supported UCI credit dataset attributes (`LIMIT_BAL`, `BILL_AMT1`–`BILL_AMT6`, `PAY_AMT1`–`PAY_AMT6`, `PAY_0`–`PAY_6`).
  3. *Original Recorded Value*: Automatically fetched from the customer's latest prediction statement data upon selecting the field, ensuring error-free baseline comparisons.
  4. *Customer-Reported Value*: User-reported monetary or payment status value.
  5. *Dispute Category*: Standardized operational classification.
  6. *Description / Reason*: Detailed explanatory text from the cardholder.

#### C. Investigation & Review Workbench Modal
- Click **Review / View** on any dispute record to inspect:
  - Complete metadata (Dispute reference, Customer ID, Category, Submission date, Reviewer).
  - Side-by-side comparison of **Original Stored Value** vs. **Customer-Reported Value**.
  - Current status badge with clear visual color coding.
  - **Investigation Notes:** Append ongoing review findings and correspondence.
  - **Dispute Status Transition:** Update status (`Received`, `Under Review`, `Resolved`, `Rejected`).
  - **Verified Correction Value:** Dedicated input field for recording audited financial figures when resolving disputes.
  - Audit timestamps (`created_at`, `updated_at`, `resolved_at`).

#### D. Customer Profile Integration (`/customers/{customer_reference}`)
- Dedicated **Customer Data Disputes** tab in the Customer Details profile view.
- Displays customer-specific dispute metrics (Total, Active/Open, Resolved, Rejected).
- Contextual **Raise Data Dispute for this Customer** button, pre-populating the customer ID.
- Chronological dispute history table with direct link to the review workbench.

---

### 22.5 Database Schema & Migration
Implemented via Alembic migration `e6f8a0b2c4d6_customer_data_disputes.py` (strictly additive, revising `d5e7a9c1b3f4`):

```sql
CREATE TABLE customer_data_disputes (
    id SERIAL PRIMARY KEY,
    dispute_reference VARCHAR(32) UNIQUE NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    customer_reference VARCHAR(64) NOT NULL,
    disputed_field VARCHAR(32) NOT NULL,
    original_value NUMERIC(14, 2) NOT NULL,
    reported_value NUMERIC(14, 2) NOT NULL,
    dispute_category VARCHAR(64) NOT NULL,
    description TEXT NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'Received',
    review_notes TEXT,
    verified_value NUMERIC(14, 2),
    reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    resolved_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_customer_data_disputes_status CHECK (status IN ('Received', 'Under Review', 'Resolved', 'Rejected')),
    CONSTRAINT ck_customer_data_disputes_category CHECK (dispute_category IN (
        'Incorrect Bill Amount', 'Incorrect Payment Amount',
        'Incorrect Repayment Status', 'Incorrect Credit Limit',
        'Other Financial Data Discrepancy'
    ))
);

CREATE INDEX ix_customer_data_disputes_customer_ref ON customer_data_disputes(customer_reference);
CREATE INDEX ix_customer_data_disputes_status ON customer_data_disputes(status);
CREATE INDEX ix_customer_data_disputes_user_id ON customer_data_disputes(user_id);
```

---

### 22.6 Dispute Tracker API Endpoints
All dispute endpoints require authentication (or active Demo Mode session) and enforce ownership isolation.

| Method | Path | Description | Access |
|---|---|---|---|
| `GET` | `/api/disputes/summary` | Dashboard metric counts (Total, Received, Under Review, Resolved, Rejected) | Authenticated |
| `GET` | `/api/disputes/meta/fields` | Supported 19 UCI credit attributes and category lists | Authenticated |
| `GET` | `/api/disputes` | Paginated list of disputes with filters (`customer_id`, `status`, `category`, `search`) | Authenticated |
| `POST` | `/api/disputes` | Create a new dispute record | Authenticated |
| `GET` | `/api/disputes/{id}` | Retrieve full dispute details by numeric ID or reference string | Authenticated |
| `PATCH` | `/api/disputes/{id}` | Update status, investigation notes, and verified correction value | Authenticated |
| `GET` | `/api/customers/{customer_reference}/disputes` | Customer dispute overview and chronological history | Authenticated |

New audit event types registered in `audit_service.py`: `DISPUTE_RAISED`, `DISPUTE_STATUS_UPDATED`, `DISPUTE_REVIEWED`.

---

### 22.7 Verification, Data Preservation & ML Integrity Evidence
1. **Zero Discrepancy in Machine Learning Model:**
   - Model artifact: `credit_default_best_model_final.pkl` SHA-256 verified against `ORIGINAL_SHA256.txt`:
     `ef00ea536cab988eaaddd66de61179ed5b93941a20d71c21df8b89a40de4ee0b` (MATCH).
   - Preprocessing code: `credit_default_preprocessing.py` SHA-256 verified:
     `3e15bb36cfb4890f14d951d8334566de13d8b00fea9a116001ee89dedf9b74a6` (MATCH).
   - Dataset & notebook: `default of credit card clients.xls` and `Credit_Card_Default_Prediction_Final.ipynb` match the original hashes in the manifest (MATCH).
   - Scored predictions re-tested with 0 discrepancies (largest absolute difference: `0.000e+00`).
2. **Database Record Preservation:**
   - 100% of existing predictions, users, audit logs, prediction outcomes, and watchlist entries preserved intact.
3. **Automated Verification:**
   - Backend lifecycle & data validation suite (`scripts/verify_disputes.py`): 6 of 6 checks passed.
   - Frontend unit test suite (`src/test/disputes.test.jsx`): 4 of 4 tests passed.
   - Production Vite frontend build (`npm run build`): Completed with 0 errors.

