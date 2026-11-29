"""Enhancement 3 - structured bulk validation, error reports, rates, limits."""
import csv
import io
import time

import pytest

from app.config import get_settings
from app.ml.feature_engineering import RAW_FEATURES
from app.utils.csv_validation import validate_row, validate_row_detailed
from tests.conftest import GOOD, SAMPLE, register_and_login
from tests.test_bulk_prediction import make_csv, upload


def rows_of(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_row_with_several_bad_fields_gives_one_error_each():
    clean, errs = validate_row_detailed({**GOOD, "AGE": "abc", "EDUCATION": "9", "LIMIT_BAL": "", "PAY_AMT1": "1.5",
                                         "BILL_AMT1": "99999999", "customer_reference": "bad ref!"})
    assert clean is None
    assert {(e["field"], e["code"]) for e in errs} == {
        ("AGE", "INVALID_TYPE"), ("EDUCATION", "INVALID_CATEGORY"), ("LIMIT_BAL", "MISSING_VALUE"),
        ("PAY_AMT1", "NOT_INTEGER"), ("BILL_AMT1", "OUT_OF_RANGE"), ("customer_reference", "INVALID_REFERENCE")}
    # the original message interface is unchanged
    assert "LIMIT_BAL is missing" in validate_row({**GOOD, "LIMIT_BAL": ""})[1]


def test_validation_rules_are_unchanged_for_valid_rows():
    clean, errs = validate_row_detailed({**GOOD, "EDUCATION": "0", "MARRIAGE": "0", "BILL_AMT1": "-500"})
    assert errs == [] and clean["EDUCATION"] == 0 and clean["BILL_AMT1"] == -500  # merged later by the original cleaning


def test_upload_reports_field_errors_rates_and_duration(client, auth):
    rows = [{**SAMPLE, "customer_reference": "OK-1"}, {**GOOD, "customer_reference": "BAD-MULTI", "AGE": "x", "SEX": "7"},
            {**GOOD, "customer_reference": "OK-2"}, {**GOOD, "customer_reference": "BAD-MISSING", "LIMIT_BAL": ""}]
    b = upload(client, auth, make_csv(rows)).json()
    assert (b["total_records"], b["valid_records"], b["invalid_records"]) == (4, 2, 2)
    assert b["success_rate"] == 0.5 and b["failure_rate"] == 0.5
    assert isinstance(b["processing_ms"], int) and b["processing_ms"] >= 0
    multi = next(e for e in b["error_rows"] if e["row_number"] == 3)  # header is row 1
    assert {f["code"] for f in multi["field_errors"]} == {"INVALID_TYPE", "INVALID_CATEGORY"}
    report = rows_of(client.get(f"/api/bulk-uploads/{b['id']}/error-report.csv", headers=auth).text)
    assert [(r["row_number"], r["field"], r["error_code"]) for r in report] == [
        ("3", "SEX", "INVALID_CATEGORY"), ("3", "AGE", "INVALID_TYPE"), ("5", "LIMIT_BAL", "MISSING_VALUE")]
    assert report[0]["customer_reference"] == "BAD-MULTI" and report[1]["submitted_value"] == "x"
    invalid_rows = rows_of(client.get(f"/api/bulk-uploads/{b['id']}/errors.csv", headers=auth).text)
    assert [r["customer_reference"] for r in invalid_rows] == ["BAD-MULTI", "BAD-MISSING"]
    assert invalid_rows[0]["AGE"] == "x"  # original values preserved
    results = rows_of(client.get("/api/predictions/export", headers=auth, params={"bulk_upload_id": b["id"]}).text)
    assert sorted(r["customer_reference"] for r in results) == ["OK-1", "OK-2"]  # invalid rows never predicted


def test_all_invalid_upload_is_failed_and_nothing_predicted(client, auth):
    b = upload(client, auth, make_csv([{**GOOD, "SEX": "3"}, {**GOOD, "AGE": "200"}])).json()
    assert b["processing_status"] == "failed" and b["valid_records"] == 0 and b["failure_rate"] == 1.0
    assert client.get("/api/predictions", headers=auth).json()["total"] == 0


def test_legacy_upload_without_field_errors_is_rechecked_not_invented(client, auth):
    from app.database import SessionLocal
    from app.models import BulkUpload
    b = upload(client, auth, make_csv([{**GOOD, "SEX": "7", "AGE": ""}])).json()
    with SessionLocal() as db:  # simulate an upload stored before field-level codes existed
        u = db.get(BulkUpload, b["id"])
        u.error_rows = [{k: v for k, v in e.items() if k != "field_errors"} for e in u.error_rows]
        u.processing_ms = None
        db.commit()
    report = rows_of(client.get(f"/api/bulk-uploads/{b['id']}/error-report.csv", headers=auth).text)
    assert {(r["field"], r["error_code"]) for r in report} == {("SEX", "INVALID_CATEGORY"), ("AGE", "MISSING_VALUE")}
    assert client.get(f"/api/bulk-uploads/{b['id']}", headers=auth).json()["processing_ms"] is None


@pytest.mark.parametrize("header,expected", [
    (["customer_reference", *RAW_FEATURES, "AGE"], "Duplicate column names: AGE"),
    (["customer_reference", *[c if c != "AGE" else "age" for c in RAW_FEATURES]], "'age' should be 'AGE'"),
    ([c for c in RAW_FEATURES if c != "PAY_6"], "Missing required columns: PAY_6"),
    ([*RAW_FEATURES, "default payment next month"], "Unexpected columns: default payment next month"),
])
def test_column_name_validation(client, auth, header, expected):
    row = ",".join("1" for _ in header)
    r = upload(client, auth, (",".join(header) + "\n" + row + "\n").encode())
    assert r.status_code == 422 and expected in r.json()["detail"]


def test_row_limit_boundary(client, auth):
    exact = upload(client, auth, make_csv([GOOD] * 5000))
    assert exact.status_code == 201 and exact.json()["valid_records"] == 5000
    over = upload(client, auth, make_csv([GOOD] * 5001))
    assert over.status_code == 422 and "limit is 5000" in over.json()["detail"]


def test_size_limit_boundary(client, auth):
    limit = int(get_settings().BULK_MAX_FILE_MB * 1024 * 1024)
    base = make_csv([GOOD])
    exact = base + b"\n" * (limit - len(base))  # blank lines are ignored by the parser
    assert len(exact) == limit
    r = upload(client, auth, exact)
    assert r.status_code == 201 and r.json()["total_records"] == 1
    assert upload(client, auth, exact + b"\n").status_code == 413


def test_large_supported_upload_matches_single_predictions(client, auth):
    rows = [{**(SAMPLE if i % 3 == 0 else GOOD), "customer_reference": f"L-{i}", "LIMIT_BAL": 20000 + i * 37} for i in range(2500)]
    t = time.perf_counter()
    b = upload(client, auth, make_csv(rows)).json()
    elapsed = time.perf_counter() - t
    assert b["valid_records"] == 2500 and b["default_count"] + b["non_default_count"] == 2500
    assert elapsed < 60, elapsed
    sample = rows[300]
    single = client.post("/api/predict", headers=auth, json={k: int(v) for k, v in sample.items() if k != "customer_reference"}).json()
    stored = client.get("/api/predictions", headers=auth, params={"search": "L-300", "bulk_upload_id": b["id"]}).json()["items"]
    assert any(abs(p["default_probability"] - single["default_probability"]) < 1e-12 for p in stored)


def test_upload_start_and_rejection_are_audited(client, auth):
    upload(client, auth, make_csv([GOOD]))
    upload(client, auth, b"x", name="bad.txt")
    logs = client.get("/api/audit-logs", headers=auth, params={"page_size": 50}).json()["items"]
    started = [l for l in logs if l["activity_type"] == "BULK_UPLOAD_STARTED"]
    done = [l for l in logs if l["activity_type"] == "BULK_UPLOAD"]
    assert len(started) == 2 and len(done) == 2
    assert sorted(l["status"] for l in done) == ["FAILURE", "SUCCESS"]


def test_error_report_ownership(client, auth):
    b = upload(client, auth, make_csv([{**GOOD, "SEX": "9"}])).json()
    other = register_and_login(client, "nosy@example.com")
    assert client.get(f"/api/bulk-uploads/{b['id']}/error-report.csv", headers=other).status_code == 404
