"""Prediction endpoints, shared workspace persistence, analytics, audit, settings."""
import pytest

from app.database import SessionLocal
from app.models import AuditLog, Prediction
from tests.conftest import GOOD, SAMPLE
from tests.test_rbac import admin  # noqa: F401


def test_predict_persists_record_with_model_version(client, auth):
    r = client.post("/api/predict", headers=auth, json={**SAMPLE, "customer_reference": "CUST-001"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["default_probability"] == pytest.approx(0.83479, abs=1e-4)
    assert body["predicted_class"] == 1 and body["threshold_used"] == 0.5
    assert body["risk_category"] == "High" and body["model_name"] == "Random Forest + SMOTENC"
    assert body["engineered_features"]["NUM_DELAYED_MONTHS"] == 2
    with SessionLocal() as db:
        p = db.get(Prediction, body["id"])
        assert p.customer_reference == "CUST-001" and p.model_version.artifact_checksum


def test_auto_reference_generated(client, auth):
    r = client.post("/api/predict", headers=auth, json=GOOD)
    assert r.json()["customer_reference"].startswith("CS-") and r.json()["predicted_class"] == 0


@pytest.mark.parametrize("patch,field", [({"SEX": 3}, "SEX"), ({"AGE": 12}, "AGE"), ({"PAY_0": 9}, "PAY_0"),
                                         ({"PAY_AMT1": -5}, "PAY_AMT1"), ({"LIMIT_BAL": 0}, "LIMIT_BAL")])
def test_invalid_inputs_return_422(client, auth, patch, field):
    r = client.post("/api/predict", headers=auth, json={**SAMPLE, **patch})
    assert r.status_code == 422 and field in r.text


def test_missing_field_returns_422(client, auth):
    data = dict(SAMPLE); data.pop("BILL_AMT3")
    assert client.post("/api/predict", headers=auth, json=data).status_code == 422


def test_list_filter_sort_paginate(client, auth):
    for i in range(3):
        client.post("/api/predict", headers=auth, json={**SAMPLE, "customer_reference": f"HIGH-{i}"})
    client.post("/api/predict", headers=auth, json={**GOOD, "customer_reference": "LOW-1"})
    r = client.get("/api/predictions", headers=auth, params={"page_size": 2})
    assert r.json()["total"] == 4 and len(r.json()["items"]) == 2
    assert client.get("/api/predictions", headers=auth, params={"search": "high"}).json()["total"] == 3
    assert client.get("/api/predictions", headers=auth, params={"predicted_class": 0}).json()["total"] == 1
    assert client.get("/api/predictions", headers=auth, params={"risk_category": "High"}).json()["total"] == 3
    assert client.get("/api/predictions", headers=auth, params={"min_prob": 0.5}).json()["total"] == 3
    items = client.get("/api/predictions", headers=auth, params={"sort": "probability", "order": "asc"}).json()["items"]
    assert items[0]["customer_reference"] == "LOW-1"


def test_shared_public_workspace_persistence(client):
    pid = client.post("/api/predict", json={**SAMPLE, "customer_reference": "SHARED-1"}).json()["id"]
    assert client.get(f"/api/predictions/{pid}").status_code == 200
    assert client.get("/api/predictions").json()["total"] == 1
    assert client.get("/api/analytics/summary").json()["total"] == 1
    assert "SHARED-1" in client.get("/api/predictions/export").text
    assert client.get(f"/api/reports/customer/{pid}").status_code == 200


def test_delete_record(client, auth):
    pid = client.post("/api/predict", headers=auth, json=SAMPLE).json()["id"]
    assert client.delete(f"/api/predictions/{pid}", headers=auth).status_code == 204
    assert client.get(f"/api/predictions/{pid}", headers=auth).status_code == 404


def test_export_selected_csv(client, auth):
    a = client.post("/api/predict", headers=auth, json={**SAMPLE, "customer_reference": "EXP-A"}).json()["id"]
    client.post("/api/predict", headers=auth, json={**GOOD, "customer_reference": "EXP-B"})
    r = client.get("/api/predictions/export", headers=auth, params={"ids": str(a)})
    lines = r.text.strip().splitlines()
    assert r.headers["content-type"].startswith("text/csv") and len(lines) == 2 and "EXP-A" in lines[1]


def test_analytics_reflect_stored_records(client, auth):
    client.post("/api/predict", headers=auth, json=SAMPLE)
    client.post("/api/predict", headers=auth, json=GOOD)
    s = client.get("/api/analytics/summary", headers=auth).json()
    assert s["total"] == 2 and s["predicted_default"] == 1 and s["risk"]["High"] == 1
    assert sum(b["count"] for b in client.get("/api/analytics/risk-distribution", headers=auth).json()["probability_histogram"]) == 2
    assert client.get("/api/analytics/trends", headers=auth).json()[0]["total"] == 2
    fb = client.get("/api/analytics/financial-behaviour", headers=auth).json()
    assert fb["count"] == 2 and sum(g["count"] for g in fb["age_groups"]) == 2
    h = client.get("/api/analytics/historical", headers=auth).json()
    assert h["rows"] == 30000 and h["default_distribution"]["default"] == 6636


def test_model_endpoints(client, auth):
    info = client.get("/api/model/info", headers=auth).json()
    assert info["saved_threshold"] == 0.5 and len(info["feature_names"]) == 35
    assert info["metadata"]["estimator_class"] == "RandomForestClassifier"
    fi = client.get("/api/model/feature-importance", headers=auth).json()["features"]
    assert len(fi) == 35 and sum(f["importance"] for f in fi) == pytest.approx(1.0)
    m = client.get("/api/model/metrics", headers=auth).json()
    assert m["metrics"]["accuracy"] == pytest.approx(0.78217, abs=1e-4)


def test_settings_mutation_protected_from_public_and_works_for_admin(client, admin):  # noqa: F811
    assert client.put("/api/settings/risk-bands", json={"low_max": 0.5, "medium_max": 0.9}).status_code == 401
    assert client.put("/api/settings/threshold", json={"threshold": 0.9, "acknowledge": True}).status_code == 401

    r = client.put("/api/settings/risk-bands", headers=admin, json={"low_max": 0.5, "medium_max": 0.9})
    assert r.status_code == 200 and r.json()["low_max"] == 0.5
    assert client.post("/api/predict", json={**SAMPLE, "customer_reference": "BAND-TEST"}).json()["risk_category"] == "Medium"
    assert client.put("/api/settings/risk-bands", headers=admin, json={"low_max": 0.7, "medium_max": 0.4}).status_code == 422

    assert client.put("/api/settings/threshold", headers=admin, json={"threshold": 0.9, "acknowledge": False}).status_code == 422
    assert client.put("/api/settings/threshold", headers=admin, json={"threshold": 0.9, "acknowledge": True}).json()["active"] == 0.9
    assert client.post("/api/predict", json=SAMPLE).json()["predicted_class"] == 0
    assert client.put("/api/settings/threshold", headers=admin, json={"threshold": None, "acknowledge": True}).json()["active"] == 0.5
    assert client.post("/api/predict", json=SAMPLE).json()["predicted_class"] == 1


def test_audit_log_recorded_and_safe(client, auth):
    client.post("/api/predict", headers=auth, json=SAMPLE)
    logs = client.get("/api/audit-logs", headers=auth).json()["items"]
    assert any(l["activity_type"] == "PREDICTION_CREATED" for l in logs)
    assert all(l["actor"] in ("Workspace", "System") for l in logs)
    with SessionLocal() as db:
        all_meta = " ".join(str(l.meta) for l in db.query(AuditLog).all())
    assert "76500" not in all_meta
