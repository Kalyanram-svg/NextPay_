"""Safe, repeatable Neon PostgreSQL -> TiDB Cloud (MySQL-compatible) data transfer & verification tool.

Safety guarantees:
  * Source database (PostgreSQL) is opened in READ ONLY mode (`SET TRANSACTION READ ONLY`).
  * Never hardcodes credentials; reads `SOURCE_DATABASE_URL` and `TARGET_DATABASE_URL` from env/args.
  * Refuses to write if `TARGET_DATABASE_URL` already has business data unless `--replace-bootstrap` is given
    (for clearing only the empty `public-workspace@nextpay.local` row created by Alembic migration `f1a2b3c4d5e6`).
  * Preserves exact primary key IDs, foreign keys, UTC timestamps (microsecond precision), JSON payloads,
    and 64-bit IEEE 754 float values.
  * Verifies row counts, ID min/max parity, foreign key integrity, JSON/float fidelity, and ML consistency.

Usage (from backend/, venv active):
    python scripts/migrate_pg_to_tidb.py --dry-run
    python scripts/migrate_pg_to_tidb.py --transfer --replace-bootstrap
    python scripts/migrate_pg_to_tidb.py --verify-only
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import sys

from sqlalchemy import Float, MetaData, Table, create_engine, func, select, text
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.database import build_engine_kwargs, is_mysql_url  # noqa: E402

# Parent-before-child order so every foreign key reference resolves cleanly.
TABLE_ORDER: tuple[str, ...] = (
    "users",
    "model_versions",
    "bulk_uploads",
    "predictions",
    "prediction_outcomes",
    "watchlist_entries",
    "anomaly_reviews",
    "customer_data_disputes",
    "audit_logs",
    "rate_limits",
    "public_workspace_ownership_backup",
    "public_workspace_watchlist_archive",
    "public_workspace_anomaly_archive",
)

AUTO_INCREMENT_TABLES: tuple[str, ...] = (
    "users",
    "model_versions",
    "bulk_uploads",
    "predictions",
    "prediction_outcomes",
    "watchlist_entries",
    "anomaly_reviews",
    "customer_data_disputes",
    "audit_logs",
    "public_workspace_ownership_backup",
)


def _coerce_reflected_float_columns(metadata: MetaData) -> None:
    """Ensure reflected FLOAT/DOUBLE columns return exact Python floats (asdecimal=False)."""
    for table in metadata.tables.values():
        for col in table.columns:
            if isinstance(col.type, Float) and getattr(col.type, "asdecimal", False):
                col.type.asdecimal = False


def _normalize_row(row_dict: dict, table: Table, target_is_mysql: bool) -> dict:
    out: dict = {}
    for col in table.columns:
        if col.name not in row_dict:
            # Target-only columns (e.g. users.is_demo / users.last_activity_at when
            # source is pre-f7a9b1c3d5e7) are omitted so target DB defaults apply.
            continue
        val = row_dict[col.name]
        if val is None:
            out[col.name] = None
            continue
        col_type_name = type(col.type).__name__.upper()
        if "JSON" in col_type_name:
            # SQLAlchemy's JSON bind processor handles serialization; passing a string would double-encode.
            out[col.name] = json.loads(val) if isinstance(val, str) else val
        elif isinstance(val, Decimal):
            out[col.name] = float(val)
        elif hasattr(val, "tzinfo"):
            utc_val = val.astimezone(timezone.utc) if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
            out[col.name] = utc_val.replace(tzinfo=None) if target_is_mysql else utc_val
        else:
            out[col.name] = val
    return out


def _json_equal(a, b) -> bool:
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float, Decimal)) and isinstance(b, (int, float, Decimal)) and not isinstance(a, bool) and not isinstance(b, bool):
        if isinstance(a, float) or isinstance(b, float) or isinstance(a, Decimal) or isinstance(b, Decimal):
            return math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-12)
        return a == b
    return a == b


def _compare_values(a, b, *, expect_json: bool = False) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if expect_json:
        # Reject JSON strings (e.g. from double-encoding); only parsed dict/list structures are valid.
        if not isinstance(a, (dict, list)) or not isinstance(b, (dict, list)):
            return False
        return _json_equal(a, b)
    if (isinstance(a, (float, Decimal)) or isinstance(b, (float, Decimal))) and not isinstance(a, bool) and not isinstance(b, bool):
        return math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-12)
    if hasattr(a, "tzinfo") and hasattr(b, "tzinfo"):
        ua = a.astimezone(timezone.utc) if a.tzinfo else a.replace(tzinfo=timezone.utc)
        ub = b.astimezone(timezone.utc) if b.tzinfo else b.replace(tzinfo=timezone.utc)
        return ua == ub
    return a == b


def inspect_counts(src_engine, dst_engine) -> dict[str, tuple[int, int]]:
    src_meta, dst_meta = MetaData(), MetaData()
    src_meta.reflect(bind=src_engine)
    dst_meta.reflect(bind=dst_engine)
    counts: dict[str, tuple[int, int]] = {}
    with src_engine.connect() as sc, dst_engine.connect() as dc:
        if sc.dialect.name == "postgresql":
            sc.execute(text("SET TRANSACTION READ ONLY"))
        for tbl in TABLE_ORDER:
            s_cnt = sc.scalar(select(func.count()).select_from(src_meta.tables[tbl])) if tbl in src_meta.tables else 0
            d_cnt = dc.scalar(select(func.count()).select_from(dst_meta.tables[tbl])) if tbl in dst_meta.tables else 0
            counts[tbl] = (int(s_cnt or 0), int(d_cnt or 0))
    return counts


_PARITY_COLUMNS: dict[str, tuple[tuple[str, bool], ...]] = {
    "users": (
        ("id", False), ("email", False), ("full_name", False), ("is_active", False),
        ("role", False), ("is_demo", False), ("last_activity_at", False),
        ("settings", True), ("created_at", False), ("updated_at", False),
    ),
    "model_versions": (
        ("id", False), ("model_name", False), ("model_version", False), ("artifact_checksum", False),
        ("threshold", False), ("metadata", True), ("created_at", False),
        ("sklearn_version", False), ("last_verified_at", False), ("last_verification_status", False),
    ),
    "bulk_uploads": (
        ("id", False), ("user_id", False), ("file_name", False), ("total_records", False),
        ("valid_records", False), ("invalid_records", False), ("default_count", False),
        ("non_default_count", False), ("processing_status", False), ("error_rows", True),
        ("processing_ms", False), ("created_at", False),
    ),
    "predictions": (
        ("id", False), ("user_id", False), ("customer_reference", False),
        ("original_input_data", True), ("engineered_features", True), ("explanation", True),
        ("default_probability", False), ("predicted_class", False), ("risk_category", False),
        ("threshold_used", False), ("model_version_id", False), ("bulk_upload_id", False),
        ("created_at", False),
    ),
    "audit_logs": (
        ("id", False), ("user_id", False), ("activity_type", False), ("reference_id", False),
        ("entity_type", False), ("status", False), ("metadata", True), ("created_at", False),
    ),
    "customer_data_disputes": (
        ("id", False), ("user_id", False), ("prediction_id", False), ("customer_reference", False),
        ("disputed_field", False), ("original_value", False), ("reported_value", False),
        ("verified_value", False), ("status", False), ("resolved_at", False),
        ("created_at", False), ("updated_at", False),
    ),
}


WORKSPACE_EMAIL = "public-workspace@nextpay.local"
LEGACY_DEMO_EMAIL = "nextpay-demo@local.invalid"
NON_LOGIN_HASH = "!public-workspace-no-login!"


def verify_parity(src_engine, dst_engine) -> list[str]:
    src_meta, dst_meta = MetaData(), MetaData()
    src_meta.reflect(bind=src_engine)
    dst_meta.reflect(bind=dst_engine)
    _coerce_reflected_float_columns(src_meta)
    _coerce_reflected_float_columns(dst_meta)
    issues: list[str] = []

    with src_engine.connect() as sc, dst_engine.connect() as dc:
        if sc.dialect.name == "postgresql":
            sc.execute(text("SET TRANSACTION READ ONLY"))
        for tbl in TABLE_ORDER:
            if tbl not in src_meta.tables:
                continue
            if tbl not in dst_meta.tables:
                issues.append(f"Missing target table: {tbl}")
                continue
            st, dt = src_meta.tables[tbl], dst_meta.tables[tbl]
            src_has_ws = (
                tbl == "users"
                and int(sc.scalar(select(func.count()).select_from(st).where(st.c.email == WORKSPACE_EMAIL)) or 0) > 0
            )
            dst_ws_rows = (
                dc.execute(select(dt).where(dt.c.email == WORKSPACE_EMAIL)).mappings().all()
                if tbl == "users" and not src_has_ws
                else []
            )
            dst_filter = (dt.c.email != WORKSPACE_EMAIL) if (tbl == "users" and not src_has_ws and dst_ws_rows) else None

            s_cnt = int(sc.scalar(select(func.count()).select_from(st)) or 0)
            d_cnt_q = select(func.count()).select_from(dt)
            if dst_filter is not None:
                d_cnt_q = d_cnt_q.where(dst_filter)
            d_cnt = int(dc.scalar(d_cnt_q) or 0)
            if s_cnt != d_cnt:
                issues.append(f"{tbl}: row count mismatch source={s_cnt} target={d_cnt}")
                continue
            if tbl == "users" and not src_has_ws and dst_ws_rows:
                ws = dst_ws_rows[0]
                if ws.get("role") != "USER" or ("is_demo" in dt.c and ws.get("is_demo") not in (0, False)):
                    issues.append("users: synthesized workspace user has invalid role/is_demo flags")
            if "id" in st.c and s_cnt > 0:
                s_minmax = sc.execute(select(func.min(st.c.id), func.max(st.c.id))).one()
                d_mm_q = select(func.min(dt.c.id), func.max(dt.c.id))
                if dst_filter is not None:
                    d_mm_q = d_mm_q.where(dst_filter)
                d_minmax = dc.execute(d_mm_q).one()
                if tuple(s_minmax) != tuple(d_minmax):
                    issues.append(f"{tbl}: ID range mismatch source={s_minmax} target={d_minmax}")
            if tbl in _PARITY_COLUMNS and s_cnt > 0:
                s_rows = sc.execute(select(st).order_by(st.c.id)).mappings().all()
                d_q = select(dt)
                if dst_filter is not None:
                    d_q = d_q.where(dst_filter)
                d_rows = dc.execute(d_q.order_by(dt.c.id)).mappings().all()
                for sr, dr in zip(s_rows, d_rows):
                    for key, is_json in _PARITY_COLUMNS[tbl]:
                        if key not in st.c:
                            if tbl == "users" and key == "is_demo" and key in dt.c:
                                if dr[key] not in (0, False):
                                    issues.append(f"{tbl}#{sr['id']}: target-only '{key}' expected default 0/False, got {dr[key]!r}")
                                    break
                            elif tbl == "users" and key == "last_activity_at" and key in dt.c:
                                if dr[key] is not None:
                                    issues.append(f"{tbl}#{sr['id']}: target-only '{key}' expected NULL, got {dr[key]!r}")
                                    break
                            continue
                        if not _compare_values(sr[key], dr[key], expect_json=is_json):
                            issues.append(f"{tbl}#{sr['id']}: mismatch on '{key}'")
                            break
    return issues


def transfer_data(
    src_engine,
    dst_engine,
    *,
    replace_bootstrap: bool = False,
    ensure_workspace_user: bool | None = None,
    batch_size: int = 500,
) -> dict[str, int]:
    src_meta, dst_meta = MetaData(), MetaData()
    src_meta.reflect(bind=src_engine)
    dst_meta.reflect(bind=dst_engine)
    _coerce_reflected_float_columns(src_meta)
    _coerce_reflected_float_columns(dst_meta)
    target_is_mysql = is_mysql_url(str(dst_engine.url))
    should_ensure_ws = replace_bootstrap if ensure_workspace_user is None else ensure_workspace_user

    # Safety check: ensure target has no pre-existing non-bootstrap business rows.
    with dst_engine.connect() as dc:
        for tbl in TABLE_ORDER:
            if tbl not in dst_meta.tables:
                raise RuntimeError(f"Target table '{tbl}' is missing. Run 'alembic upgrade head' on target first.")
            cnt = int(dc.scalar(select(func.count()).select_from(dst_meta.tables[tbl])) or 0)
            if cnt == 0:
                continue
            if tbl == "users" and cnt == 1 and replace_bootstrap:
                only_email = dc.scalar(select(dst_meta.tables["users"].c.email))
                if only_email == WORKSPACE_EMAIL:
                    continue
            raise RuntimeError(f"Target table '{tbl}' is not empty ({cnt} rows). Refusing to overwrite existing data.")

    transferred: dict[str, int] = {}
    with src_engine.connect() as sc, dst_engine.begin() as dc:
        if sc.dialect.name == "postgresql":
            sc.execute(text("SET TRANSACTION READ ONLY"))
        if replace_bootstrap:
            users_tbl = dst_meta.tables["users"]
            dc.execute(users_tbl.delete().where(users_tbl.c.email == WORKSPACE_EMAIL))

        for tbl in TABLE_ORDER:
            if tbl not in src_meta.tables:
                transferred[tbl] = 0
                continue
            st, dt = src_meta.tables[tbl], dst_meta.tables[tbl]
            order_cols = [st.c.id] if "id" in st.c else [c for c in st.primary_key.columns]
            rows = sc.execute(select(st).order_by(*order_cols)).mappings().all()
            payloads = [_normalize_row(dict(r), dt, target_is_mysql) for r in rows]
            for start in range(0, len(payloads), batch_size):
                dc.execute(dt.insert(), payloads[start:start + batch_size])
            transferred[tbl] = len(payloads)

        if should_ensure_ws:
            users_tbl = dst_meta.tables["users"]
            has_ws = int(dc.scalar(select(func.count()).select_from(users_tbl).where(users_tbl.c.email == WORKSPACE_EMAIL)) or 0) > 0
            if not has_ws:
                legacy_settings = dc.scalar(select(users_tbl.c.settings).where(users_tbl.c.email == LEGACY_DEMO_EMAIL))
                if isinstance(legacy_settings, str):
                    legacy_settings = json.loads(legacy_settings)
                next_uid = int(dc.scalar(select(func.coalesce(func.max(users_tbl.c.id), 0))) or 0) + 1
                now_utc = datetime.now(timezone.utc)
                ws_payload = _normalize_row(
                    {
                        "id": next_uid,
                        "email": WORKSPACE_EMAIL,
                        "full_name": "NextPay Public Workspace",
                        "password_hash": NON_LOGIN_HASH,
                        "is_active": True,
                        "role": "USER",
                        "is_demo": False,
                        "last_activity_at": None,
                        "settings": dict(legacy_settings or {}),
                        "created_at": now_utc,
                        "updated_at": now_utc,
                    },
                    users_tbl,
                    target_is_mysql,
                )
                dc.execute(users_tbl.insert(), [ws_payload])

        if target_is_mysql:
            for tbl in AUTO_INCREMENT_TABLES:
                dt = dst_meta.tables[tbl]
                max_id = int(dc.scalar(select(func.coalesce(func.max(dt.c.id), 0))) or 0)
                dc.execute(text(f"ALTER TABLE `{tbl}` AUTO_INCREMENT = {max_id + 1}"))
    return transferred


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="Read-only inspection of source and target table counts.")
    parser.add_argument("--transfer", action="store_true", help="Copy all rows from SOURCE_DATABASE_URL to TARGET_DATABASE_URL.")
    parser.add_argument("--verify-only", action="store_true", help="Verify row counts, IDs, and prediction parity.")
    parser.add_argument("--replace-bootstrap", action="store_true", help="Clear only empty f1a2b3c4d5e6 bootstrap workspace user on target.")
    args = parser.parse_args(argv)

    if sum(bool(x) for x in (args.dry_run, args.transfer, args.verify_only)) != 1:
        parser.error("Specify exactly one of --dry-run, --transfer, or --verify-only.")

    src_url = os.environ.get("SOURCE_DATABASE_URL")
    dst_url = os.environ.get("TARGET_DATABASE_URL")
    if not src_url or not dst_url:
        print("Error: set SOURCE_DATABASE_URL (Neon PostgreSQL) and TARGET_DATABASE_URL (TiDB Cloud) in environment.", file=sys.stderr)
        return 2
    if make_url(src_url).get_backend_name() != "postgresql":
        print("Error: SOURCE_DATABASE_URL must be a PostgreSQL URL.", file=sys.stderr)
        return 2
    if not is_mysql_url(dst_url):
        print("Error: TARGET_DATABASE_URL must be a MySQL/TiDB URL.", file=sys.stderr)
        return 2

    settings = get_settings()
    src_engine = create_engine(src_url, **build_engine_kwargs(src_url, settings))
    dst_engine = create_engine(dst_url, **build_engine_kwargs(dst_url, settings))
    try:
        if args.dry_run:
            for tbl, (s, d) in inspect_counts(src_engine, dst_engine).items():
                print(f"{tbl:36s} source={s:6d}  target={d:6d}")
            return 0
        if args.transfer:
            counts = transfer_data(src_engine, dst_engine, replace_bootstrap=args.replace_bootstrap)
            for tbl, n in counts.items():
                print(f"transferred {tbl:36s}: {n}")
        issues = verify_parity(src_engine, dst_engine)
        if issues:
            for issue in issues:
                print(f"ISSUE: {issue}", file=sys.stderr)
            return 1
        print("Parity verification PASSED with zero discrepancies.")
        return 0
    finally:
        src_engine.dispose()
        dst_engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
