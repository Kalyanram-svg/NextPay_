"""v1.2 features: suggestions, what-if simulator, outcomes, history, latest view, CSV preview, risk summary PDF."""
import io
from datetime import datetime, timezone

import pytest
from pypdf import PdfReader
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Prediction, PredictionOutcome
from app.services.suggestion_service import suggestions_for
from tests.conftest import GOOD, SAMPLE, register_and_login
from tests.helpers import make_prediction
from tests.test_bulk_prediction import make_csv

UTC = timezone.utc


def pred_count():
    with SessionLocal() as db:
        return db.scalar(select(func.count(Prediction.id)))


# ---------------------------------------------------------------- suggestions
def test_suggestions_depend_on_the_customers_inputs(client, auth):
    high = make_prediction(client, auth, "SUG-HIGH")
    low = make_prediction(client, auth, "SUG-LOW", high=False)
    h = client.get(f"/api/predictions/{high['id']}/suggestions", headers=auth).json()
    lo = client.get(f"/api/predictions/{low['id']}/suggestions", headers=auth).json()
    codes = {s["code"] for s in h["suggestions"]}
    assert {"REPAYMENT_DELAYS", "HIGH_UTILISATION"} <= codes
    delay = next(s for s in h["suggestions"] if s["code"] == "REPAYMENT_DELAYS")
    assert delay["text"] == "Review recent repayment delays and ensure outstanding dues are addressed on time."
    assert "2 of 6 months" in delay["evidence"] and "September, August" in delay["evidence"]
    util = next(s for s in h["suggestions"] if s["code"] == "HIGH_UTILISATION")
    assert "96%" in util["evidence"] and "76,500" in util["evidence"]
    assert h["positive_message"] is None and h["source"] == "rule_based"
    assert "not change the prediction" in h["disclaimer"] and "does not guarantee" in h["disclaimer"]
    assert {s["code"] for s in lo["suggestions"]} != codes  # different customers, different suggestions


def test_positive_message_when_nothing_flagged():
    clean = {**GOOD, "BILL_AMT1": 5000, "BILL_AMT2": 6000, "BILL_AMT3": 7000, "PAY_AMT1": 5000, "LIMIT_BAL": 200000}
    from app.ml.feature_engineering import build_model_input, engineered_dict
    import pandas as pd
    X = build_model_input(pd.DataFrame([clean]), list(__import__("app.ml.feature_engineering", fromlist=["x"]).RAW_FEATURES
                                                     + __import__("app.ml.feature_engineering", fromlist=["x"]).ENGINEERED_FEATURES))
    r = suggestions_for(clean, engineered_dict(X, 0))
    assert r["suggestions"] == [] and "No significant risk indicators" in r["positive_message"]


@pytest.mark.parametrize("patch,code", [
    ({"PAY_AMT1": 0, "PAY_AMT2": 0, "PAY_AMT3": 0, "PAY_AMT4": 0, "PAY_AMT5": 0, "PAY_AMT6": 0}, "LOW_PAYMENTS"),
    ({"BILL_AMT1": 40000, "BILL_AMT2": 30000, "BILL_AMT3": 20000, "BILL_AMT4": 10000, "PAY_AMT1": 40000}, "RISING_BALANCE"),
    ({**{f"BILL_AMT{i}": 12000 for i in range(1, 7)}, **{f"PAY_AMT{i}": 3000 for i in range(2, 7)}, "PAY_AMT1": 0},
     "NO_RECENT_PAYMENT"),  # paid 21% overall (no LOW_PAYMENTS), but nothing in September
])
def test_each_rule_fires_on_its_condition(client, auth, patch, code):
    body = client.post("/api/predict", headers=auth, json={**GOOD, **patch}).json()
    got = {s["code"] for s in client.get(f"/api/predictions/{body['id']}/suggestions", headers=auth).json()["suggestions"]}
    assert code in got


# ---------------------------------------------------------------- what-if simulator
def test_simulation_uses_the_model_and_stores_nothing(client, auth):
    original = make_prediction(client, auth, "SIM-1")
    before = pred_count()
    improved = {**SAMPLE, "PAY_0": -1, "PAY_2": -1, "PAY_AMT1": 20000}
    r = client.post("/api/predict/simulate", headers=auth, json={"prediction_id": original["id"], "inputs": improved})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["simulated"] is True and b["stored"] is False
    assert b["original"]["default_probability"] == original["default_probability"]
    # the simulated probability equals a real prediction for the same inputs (same model, same code path)
    real = client.post("/api/predict", headers=auth, json=improved).json()["default_probability"]
    assert b["simulation"]["default_probability"] == pytest.approx(real, abs=1e-12)
    assert b["simulation"]["default_probability"] < b["original"]["default_probability"]
    assert {c["field"] for c in b["changed_fields"]} == {"PAY_0", "PAY_2", "PAY_AMT1"}
    assert pred_count() == before + 1  # +1 only from the explicit /predict call above, none from the simulation
    stored = client.get(f"/api/predictions/{original['id']}", headers=auth).json()
    assert stored["original_input_data"] == {k: v for k, v in SAMPLE.items()} and stored["default_probability"] == original["default_probability"]


def test_unchanged_simulation_reproduces_the_original(client, auth):
    original = make_prediction(client, auth, "SIM-SAME")
    b = client.post("/api/predict/simulate", headers=auth, json={"prediction_id": original["id"], "inputs": SAMPLE}).json()
    assert b["simulation"]["default_probability"] == pytest.approx(original["default_probability"], abs=1e-12)
    assert b["changed_fields"] == [] and b["simulation"]["risk_category"] == original["risk_category"]


def test_simulation_uses_the_configured_threshold(client, auth):
    original = make_prediction(client, auth, "SIM-THR")
    client.put("/api/settings/threshold", headers=auth, json={"threshold": 0.9, "acknowledge": True})
    b = client.post("/api/predict/simulate", headers=auth, json={"prediction_id": original["id"], "inputs": SAMPLE}).json()
    assert b["simulation"]["threshold_used"] == 0.9 and b["simulation"]["predicted_class"] == 0


def test_simulation_validation_ownership_and_model_unavailable(client, auth):
    original = make_prediction(client, auth, "SIM-V")
    bad = client.post("/api/predict/simulate", headers=auth, json={"prediction_id": original["id"], "inputs": {**SAMPLE, "SEX": 5}})
    assert bad.status_code == 422
    other = register_and_login(client, "simthief@example.com")
    assert client.post("/api/predict/simulate", headers=other, json={"prediction_id": original["id"], "inputs": SAMPLE}).status_code == 404
    assert client.post("/api/predict/simulate", headers=auth, json={"prediction_id": 999999, "inputs": SAMPLE}).status_code == 404
    saved = client.app.state.model
    client.app.state.model = None
    try:
        assert client.post("/api/predict/simulate", headers=auth, json={"prediction_id": original["id"], "inputs": SAMPLE}).status_code == 503
    finally:
        client.app.state.model = saved
    log = client.get("/api/audit-logs", headers=auth, params={"activity_type": "SIMULATION_RUN"}).json()["items"]
    assert "76500" not in str(log)


# ---------------------------------------------------------------- outcomes
def test_outcome_defaults_to_pending_and_can_be_updated(client, auth):
    p = make_prediction(client, auth, "OUT-1")
    o = client.get(f"/api/predictions/{p['id']}/outcome", headers=auth).json()
    assert o["actual_outcome"] == "PENDING" and o["recorded"] is False and o["prediction_correct"] is None
    u = client.put(f"/api/predictions/{p['id']}/outcome", headers=auth, json={"outcome": "DEFAULTED", "note": "Confirmed by collections"}).json()
    assert u["actual_outcome"] == "DEFAULTED" and u["prediction_correct"] is True and u["last_updated"]
    u2 = client.put(f"/api/predictions/{p['id']}/outcome", headers=auth, json={"outcome": "PAID"}).json()
    assert u2["actual_outcome"] == "PAID" and u2["prediction_correct"] is False
    with SessionLocal() as db:
        assert db.scalar(select(func.count(PredictionOutcome.id))) == 1  # updated, not duplicated
    stored = client.get(f"/api/predictions/{p['id']}", headers=auth).json()
    assert stored["predicted_class"] == 1 and stored["default_probability"] == p["default_probability"]  # never overwritten
    types = [l["activity_type"] for l in client.get("/api/audit-logs", headers=auth).json()["items"]]
    assert types.count("OUTCOME_UPDATED") == 2


def test_invalid_and_unauthorised_outcome_updates(client, auth):
    p = make_prediction(client, auth, "OUT-2")
    assert client.put(f"/api/predictions/{p['id']}/outcome", headers=auth, json={"outcome": "MAYBE"}).status_code == 422
    assert client.put(f"/api/predictions/{p['id']}/outcome", headers=auth, json={"outcome": "PAID", "note": "x" * 201}).status_code == 422
    other = register_and_login(client, "outthief@example.com")
    assert client.put(f"/api/predictions/{p['id']}/outcome", headers=other, json={"outcome": "PAID"}).status_code == 404
    assert client.get(f"/api/predictions/{p['id']}/outcome", headers=other).status_code == 404
    assert client.put("/api/predictions/999999/outcome", headers=auth, json={"outcome": "PAID"}).status_code == 404


def test_outcome_accuracy_excludes_pending(client, auth):
    tp = make_prediction(client, auth, "TP")                 # predicted default
    fp = make_prediction(client, auth, "FP")                 # predicted default
    tn = make_prediction(client, auth, "TN", high=False)     # predicted no default
    make_prediction(client, auth, "PENDING-1")
    make_prediction(client, auth, "PENDING-2", high=False)
    for p, outcome in [(tp, "DEFAULTED"), (fp, "PAID"), (tn, "PAID")]:
        client.put(f"/api/predictions/{p['id']}/outcome", headers=auth, json={"outcome": outcome})
    s = client.get("/api/analytics/outcomes", headers=auth).json()
    assert (s["total_predictions"], s["verified"], s["pending"]) == (5, 3, 2)
    assert (s["correct"], s["incorrect"], s["actual_defaults"], s["successful_payments"]) == (2, 1, 1, 2)
    assert s["verified_accuracy"] == pytest.approx(2 / 3)
    assert s["breakdown"] == {"true_positive": 1, "false_positive": 1, "false_negative": 0, "true_negative": 1}
    empty = client.get("/api/analytics/outcomes", headers=register_and_login(client, "fresh@example.com")).json()
    assert empty["verified_accuracy"] is None and empty["verified"] == 0  # no misleading 0% accuracy


# ---------------------------------------------------------------- history and latest view
def test_history_is_chronological_and_never_mixes_customers(client, auth):
    a1 = make_prediction(client, auth, "HIST-A", high=False, at=datetime(2026, 9, 10, 6, tzinfo=UTC))
    make_prediction(client, auth, "HIST-B", at=datetime(2026, 10, 1, 6, tzinfo=UTC))
    a2 = make_prediction(client, auth, "HIST-A", at=datetime(2026, 11, 10, 6, tzinfo=UTC))
    a0 = make_prediction(client, auth, "HIST-A", at=datetime(2026, 8, 1, 6, tzinfo=UTC))
    other = register_and_login(client, "histother@example.com")
    make_prediction(client, other, "HIST-A")  # same reference, different user
    client.put(f"/api/predictions/{a2['id']}/outcome", headers=auth, json={"outcome": "DEFAULTED"})
    h = client.get(f"/api/predictions/{a1['id']}/history", headers=auth).json()
    assert [r["id"] for r in h["records"]] == [a0["id"], a1["id"], a2["id"]]
    assert [r["is_current"] for r in h["records"]] == [False, True, False]
    assert h["records"][2]["actual_outcome"] == "DEFAULTED" and h["records"][0]["actual_outcome"] == "PENDING"
    assert client.get(f"/api/predictions/{a1['id']}/history", headers=other).status_code == 404


def test_single_record_history(client, auth):
    p = make_prediction(client, auth, "ONLY-ONE")
    assert len(client.get(f"/api/predictions/{p['id']}/history", headers=auth).json()["records"]) == 1


def test_latest_only_view(client, auth):
    make_prediction(client, auth, "L-1", high=False, at=datetime(2026, 9, 1, tzinfo=UTC))
    newest = make_prediction(client, auth, "L-1", at=datetime(2026, 11, 1, tzinfo=UTC))
    make_prediction(client, auth, "L-2", high=False)
    all_rows = client.get("/api/predictions", headers=auth).json()
    latest = client.get("/api/predictions", headers=auth, params={"latest_only": True}).json()
    assert all_rows["total"] == 3 and latest["total"] == 2
    l1 = next(i for i in latest["items"] if i["customer_reference"] == "L-1")
    assert l1["id"] == newest["id"] and l1["reference_record_count"] == 2 and l1["risk_category"] == "High"
    assert all(i["reference_record_count"] is None for i in all_rows["items"])  # unchanged default contract
    assert client.get("/api/predictions", headers=auth, params={"latest_only": True, "risk_category": "Low"}).json()["total"] == 1


# ---------------------------------------------------------------- CSV preview
def preview(client, auth, content, name="p.csv"):
    return client.post("/api/predict/bulk/preview", headers=auth, files={"file": (name, content, "text/csv")})


def test_preview_valid_file_shows_rows_and_stores_nothing(client, auth):
    before = pred_count()
    rows = [{**GOOD, "customer_reference": f"PV-{i}"} for i in range(12)]
    r = preview(client, auth, make_csv(rows)).json()
    assert (r["total_rows"], r["total_columns"], r["valid_rows"], r["invalid_rows"]) == (12, 24, 12, 0)
    assert r["columns"][0] == "customer_reference" and len(r["preview_rows"]) == 10
    assert r["preview_rows"][0]["customer_reference"] == "PV-0" and r["can_proceed"] is True and r["file_errors"] == []
    assert pred_count() == before


def test_preview_reports_problems(client, auth):
    rows = [GOOD, {**GOOD, "AGE": "abc"}, {k: "" for k in GOOD}, {**GOOD, "EDUCATION": "9"}]
    content = make_csv(rows).replace(b"\r\n", b"\n")
    lines = content.split(b"\n")
    content = b"\n".join(lines[:2] + [b""] + lines[2:])  # a blank line after the first data row
    r = preview(client, auth, content).json()
    assert r["blank_lines"] == 1 and r["empty_rows"] == 1 and r["invalid_rows"] == 3 and r["valid_rows"] == 1
    assert r["can_proceed"] is True
    codes = {(e["field"], e["code"]) for e in r["error_summary"]}
    assert ("AGE", "INVALID_TYPE") in codes and ("EDUCATION", "INVALID_CATEGORY") in codes
    age = next(e for e in r["sample_errors"] if e["field"] == "AGE")
    assert age["row_number"] == 4  # physical line: header=1, row=2, blank=3, bad AGE=4


@pytest.mark.parametrize("content,expected", [
    (b"", "The file is empty"),
    (b"\xff\xfe\x00bad", "could not be read"),
    (b"customer_reference,LIMIT_BAL\nX,1\n", "Missing required columns"),
])
def test_preview_file_level_errors(client, auth, content, expected):
    r = preview(client, auth, content).json()
    assert r["can_proceed"] is False and any(expected in e for e in r["file_errors"])


def test_preview_missing_columns_listed_and_limits(client, auth):
    r = preview(client, auth, b"LIMIT_BAL,SEX\n1,1\n").json()
    assert "PAY_6" in r["missing_columns"] and r["columns"] == ["LIMIT_BAL", "SEX"]
    assert preview(client, auth, b"a", name="x.txt").status_code == 415
    assert preview(client, auth, b"x" * (5 * 1024 * 1024 + 1)).status_code == 413
    assert client.post("/api/predict/bulk/preview", files={"file": ("p.csv", b"a", "text/csv")}).status_code == 401


def test_bulk_upload_reports_physical_line_numbers_with_blank_lines(client, auth):
    content = make_csv([GOOD, {**GOOD, "SEX": "7"}]).replace(b"\r\n", b"\n")
    lines = content.split(b"\n")
    content = b"\n".join(lines[:2] + [b"", b""] + lines[2:])  # two blank lines before the bad row
    b = client.post("/api/predict/bulk", headers=auth, files={"file": ("blank.csv", content, "text/csv")}).json()
    assert b["error_rows"][0]["row_number"] == 5  # header 1, good 2, blanks 3-4, bad 5


# ---------------------------------------------------------------- Customer Risk Summary PDF
def pdf_text(content):
    reader = PdfReader(io.BytesIO(content))
    return "\n".join(p.extract_text() for p in reader.pages)


def test_risk_summary_pdf_has_all_sections(client, auth):
    first = make_prediction(client, auth, "SUM-1", high=False, at=datetime(2026, 9, 1, 6, tzinfo=UTC))
    p = make_prediction(client, auth, "SUM-1")
    client.put(f"/api/predictions/{first['id']}/outcome", headers=auth, json={"outcome": "PAID"})
    r = client.get(f"/api/reports/customer/{p['id']}/summary", headers=auth)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    t = pdf_text(r.content)
    for expected in ["NextPay", "Customer Risk Summary", "Report generated", "A. Customer information", "SUM-1",
                     "NT$ 80,000", "B. Prediction results", "83.5%", "High", "Likely to default",
                     "C. Risk explanations (model)", "SHAP contributions", "D. Risk improvement suggestions (rule-based)",
                     "Repayment delays", "E. Prediction history", "(this report)", "Paid successfully",
                     "F. Actual outcome", "Pending (not yet verified)", "Never recorded", "not verified against bank", "Page 1 of"]:
        assert expected in t, expected


def test_risk_summary_for_bulk_record_and_ownership(client, auth):
    b = client.post("/api/predict/bulk", headers=auth, files={"file": ("s.csv", make_csv([GOOD]), "text/csv")}).json()
    pid = client.get("/api/predictions", headers=auth, params={"bulk_upload_id": b["id"]}).json()["items"][0]["id"]
    t = pdf_text(client.get(f"/api/reports/customer/{pid}/summary", headers=auth).content)
    assert "SHAP contributions" in t  # computed for the report from the same verified model
    assert client.get(f"/api/predictions/{pid}", headers=auth).json()["explanation"] is None  # ...but not stored
    other = register_and_login(client, "pdfother@example.com")
    assert client.get(f"/api/reports/customer/{pid}/summary", headers=other).status_code == 404
