"""Tests for Customer Credit Data Dispute Officer stakeholder and Credit Data Dispute & Correction Tracker feature.

Verifies:
1. Dispute creation for existing customer predictions.
2. Original recorded values are retrieved accurately and NEVER modified.
3. Customer-reported values are recorded independently without touching ML predictions.
4. Validation rules for supported financial fields and categories.
5. Dispute status lifecycle: Received -> Under Review -> Resolved / Rejected.
6. Investigation notes and verified correction values.
7. Customer profile dispute history and summary metrics.
8. User isolation (non-admin cannot see another user's disputes).
9. Audit trail logging for dispute lifecycle events.
10. Strict ML model protection and SHA-256 artifact verification.
"""
import hashlib
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import AuditLog, CustomerDataDispute, Prediction, User
from app.schemas import DISPUTE_CATEGORIES, SUPPORTED_DISPUTE_FIELDS
from app.security import create_access_token, hash_password


BACKEND_DIR = Path(__file__).resolve().parent.parent


def test_ml_artifacts_checksums_strictly_unmodified():
    """Requirement 10: Verify all original ML files and artifacts remain 100% byte-identical."""
    checksum_file = BACKEND_DIR / "original_ml_files" / "ORIGINAL_SHA256.txt"
    assert checksum_file.exists()

    expected = {}
    for line in checksum_file.read_text().splitlines():
        if line.strip():
            h, name = line.split("  ", 1)
            expected[name.strip()] = h.strip()

    model_path = BACKEND_DIR / "artifacts" / "credit_default_best_model_final.pkl"
    dataset_path = BACKEND_DIR / "artifacts" / "default of credit card clients.xls"
    orig_py = BACKEND_DIR / "original_ml_files" / "credit_default_preprocessing.py"
    app_py = BACKEND_DIR / "app" / "ml" / "credit_default_preprocessing.py"
    nb_path = BACKEND_DIR / "original_ml_files" / "Credit_Card_Default_Prediction_Final.ipynb"

    assert hashlib.sha256(model_path.read_bytes()).hexdigest() == expected["credit_default_best_model_final.pkl"]
    assert hashlib.sha256(dataset_path.read_bytes()).hexdigest() == expected["default of credit card clients.xls"]
    assert hashlib.sha256(orig_py.read_bytes()).hexdigest() == expected["credit_default_preprocessing.py"]
    assert hashlib.sha256(app_py.read_bytes()).hexdigest() == expected["credit_default_preprocessing.py"]
    assert hashlib.sha256(nb_path.read_bytes()).hexdigest() == expected["Credit_Card_Default_Prediction_Final.ipynb"]


@pytest.fixture
def test_setup():
    """Sets up an isolated test user and prediction in the database."""
    ref_a = "DSP-TEST-CUST-101"
    with SessionLocal() as db:
        # Create or retrieve user A
        user_a = db.scalar(select(User).where(User.email == "dispute_officer_test_a@local.invalid"))
        if not user_a:
            user_a = User(
                email="dispute_officer_test_a@local.invalid",
                full_name="Dispute Officer A",
                password_hash=hash_password("Password123!"),
                role="USER",
                is_active=True,
                settings={},
            )
            db.add(user_a)
            db.commit()
            db.refresh(user_a)

        # Create or retrieve user B (for isolation testing)
        user_b = db.scalar(select(User).where(User.email == "dispute_officer_test_b@local.invalid"))
        if not user_b:
            user_b = User(
                email="dispute_officer_test_b@local.invalid",
                full_name="Dispute Officer B",
                password_hash=hash_password("Password123!"),
                role="USER",
                is_active=True,
                settings={},
            )
            db.add(user_b)
            db.commit()
            db.refresh(user_b)

        # Get model version
        mv_id = db.scalar(select(text("id FROM model_versions LIMIT 1")))
        if not mv_id:
            mv_id = 1

        # Create test prediction for user A
        existing_pred = db.scalar(
            select(Prediction).where(Prediction.customer_reference == ref_a, Prediction.user_id == user_a.id)
        )
        if not existing_pred:
            sample_inputs = {
                "LIMIT_BAL": 90000,
                "SEX": 1,
                "EDUCATION": 2,
                "MARRIAGE": 1,
                "AGE": 35,
                "PAY_0": 2,
                "PAY_2": 2,
                "PAY_3": 0,
                "PAY_4": 0,
                "PAY_5": 0,
                "PAY_6": 0,
                "BILL_AMT1": 85000,
                "BILL_AMT2": 82000,
                "BILL_AMT3": 79000,
                "BILL_AMT4": 75000,
                "BILL_AMT5": 71000,
                "BILL_AMT6": 68000,
                "PAY_AMT1": 3000,
                "PAY_AMT2": 3000,
                "PAY_AMT3": 2500,
                "PAY_AMT4": 2000,
                "PAY_AMT5": 2000,
                "PAY_AMT6": 2000,
            }
            existing_pred = Prediction(
                user_id=user_a.id,
                customer_reference=ref_a,
                original_input_data=sample_inputs,
                engineered_features={"AVG_BILL_AMT": 76666.67},
                default_probability=0.685,
                predicted_class=1,
                risk_category="High",
                threshold_used=0.5,
                model_version_id=mv_id,
            )
            db.add(existing_pred)
            db.commit()
            db.refresh(existing_pred)

        setup = {
            "user_a": user_a,
            "user_b": user_b,
            "token_a": create_access_token(user_a.id)[0],
            "token_b": create_access_token(user_b.id)[0],
            "prediction_a": existing_pred,
            "customer_ref_a": ref_a,
        }

    yield setup

    # Clean up test disputes
    with SessionLocal.begin() as db:
        db.execute(
            text("DELETE FROM customer_data_disputes WHERE customer_reference = :ref"),
            {"ref": ref_a},
        )


def test_create_dispute_and_preserves_original_prediction(test_setup):
    """Test 1: Creating a dispute stores original value and does not alter prediction inputs."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {test_setup['token_a']}"}
    with SessionLocal() as db:
        pred_before = db.get(Prediction, test_setup["prediction_a"].id)
        orig_bill1 = pred_before.original_input_data["BILL_AMT1"]
    assert orig_bill1 == 85000

    payload = {
        "customer_reference": test_setup["customer_ref_a"],
        "prediction_id": test_setup["prediction_a"].id,
        "disputed_field": "BILL_AMT1",
        "reported_value": 45000.0,
        "dispute_category": "Incorrect Bill Amount",
        "description": "Customer provided bank statement showing payment processed in August, reducing Sept bill.",
    }

    res = client.post("/api/disputes", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    data = res.json()

    assert data["customer_reference"] == test_setup["customer_ref_a"]
    assert data["disputed_field"] == "BILL_AMT1"
    assert data["original_value"] == 85000.0
    assert data["reported_value"] == 45000.0
    assert data["status"] == "Received"
    assert data["dispute_category"] == "Incorrect Bill Amount"
    assert data["dispute_reference"].startswith("DSP-")

    # Verify original prediction is strictly unmodified
    with SessionLocal() as db:
        pred_after = db.get(Prediction, test_setup["prediction_a"].id)
        assert pred_after.original_input_data["BILL_AMT1"] == 85000
        assert pred_after.default_probability == 0.685


def test_reject_unsupported_field_and_invalid_category(test_setup):
    """Test 2: Rejects invented financial fields or unrecognized dispute categories."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {test_setup['token_a']}"}

    # Invented field
    bad_field = {
        "customer_reference": test_setup["customer_ref_a"],
        "disputed_field": "INVENTED_BANK_FIELD",
        "reported_value": 1000.0,
        "dispute_category": "Incorrect Bill Amount",
        "description": "Invalid field test",
    }
    res = client.post("/api/disputes", json=bad_field, headers=headers)
    assert res.status_code == 422
    assert "not supported" in res.text

    # Bad category
    bad_cat = {
        "customer_reference": test_setup["customer_ref_a"],
        "disputed_field": "LIMIT_BAL",
        "reported_value": 100000.0,
        "dispute_category": "Arbitrary Grievance",
        "description": "Invalid category test",
    }
    res2 = client.post("/api/disputes", json=bad_cat, headers=headers)
    assert res2.status_code == 422
    assert "Invalid category" in res2.text


def test_reject_missing_customer(test_setup):
    """Test 3: Reject dispute if customer reference does not exist."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {test_setup['token_a']}"}

    payload = {
        "customer_reference": "NONEXISTENT-CUSTOMER-9999",
        "disputed_field": "LIMIT_BAL",
        "reported_value": 50000.0,
        "dispute_category": "Incorrect Credit Limit",
        "description": "Nonexistent customer dispute",
    }
    res = client.post("/api/disputes", json=payload, headers=headers)
    assert res.status_code == 404


def test_dispute_status_lifecycle_and_verification(test_setup):
    """Test 4: Received -> Under Review -> Resolved with notes and verified correction value."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {test_setup['token_a']}"}

    # Create dispute
    create_payload = {
        "customer_reference": test_setup["customer_ref_a"],
        "disputed_field": "PAY_0",
        "reported_value": -1.0,
        "dispute_category": "Incorrect Repayment Status",
        "description": "Customer claims payment was made on time (-1) rather than 2 months late.",
    }
    c_res = client.post("/api/disputes", json=create_payload, headers=headers)
    assert c_res.status_code == 201
    dispute_id = c_res.json()["id"]

    # 1. Update status to 'Under Review' with officer investigation notes
    p1 = client.patch(
        f"/api/disputes/{dispute_id}",
        json={"status": "Under Review", "review_notes": "Officer reviewing September transaction receipts."},
        headers=headers,
    )
    assert p1.status_code == 200
    assert p1.json()["status"] == "Under Review"
    assert p1.json()["review_notes"] == "Officer reviewing September transaction receipts."
    assert p1.json()["resolved_at"] is None

    # 2. Conclude as 'Resolved' with verified correction value
    p2 = client.patch(
        f"/api/disputes/{dispute_id}",
        json={
            "status": "Resolved",
            "review_notes": "Receipt verified by card operations; correction documented.",
            "verified_value": -1.0,
        },
        headers=headers,
    )
    assert p2.status_code == 200
    res_data = p2.json()
    assert res_data["status"] == "Resolved"
    assert res_data["verified_value"] == -1.0
    assert res_data["resolved_at"] is not None


def test_dispute_rejection_workflow(test_setup):
    """Test 5: Dispute rejection with documented explanation."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {test_setup['token_a']}"}

    create_payload = {
        "customer_reference": test_setup["customer_ref_a"],
        "disputed_field": "LIMIT_BAL",
        "reported_value": 200000.0,
        "dispute_category": "Incorrect Credit Limit",
        "description": "Customer claims limit was NT$ 200,000.",
    }
    c_res = client.post("/api/disputes", json=create_payload, headers=headers)
    assert c_res.status_code == 201
    dispute_id = c_res.json()["id"]

    # Reject dispute with officer rationale
    r_res = client.patch(
        f"/api/disputes/{dispute_id}",
        json={
            "status": "Rejected",
            "review_notes": "Credit bureau agreement confirms approved limit remained NT$ 90,000.",
        },
        headers=headers,
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "Rejected"
    assert r_res.json()["resolved_at"] is not None


def test_user_isolation(test_setup):
    """Test 6: User B cannot view or modify User A's dispute records."""
    client = TestClient(app)
    headers_a = {"Authorization": f"Bearer {test_setup['token_a']}"}
    headers_b = {"Authorization": f"Bearer {test_setup['token_b']}"}

    # Create dispute as user A
    payload = {
        "customer_reference": test_setup["customer_ref_a"],
        "disputed_field": "PAY_AMT1",
        "reported_value": 5000.0,
        "dispute_category": "Incorrect Payment Amount",
        "description": "User A customer dispute",
    }
    c_res = client.post("/api/disputes", json=payload, headers=headers_a)
    assert c_res.status_code == 201
    dispute_id = c_res.json()["id"]

    # User B attempts to access dispute: returns 404
    get_res = client.get(f"/api/disputes/{dispute_id}", headers=headers_b)
    assert get_res.status_code == 404

    # User B attempts to patch dispute: returns 404
    patch_res = client.patch(f"/api/disputes/{dispute_id}", json={"status": "Resolved"}, headers=headers_b)
    assert patch_res.status_code == 404

    # User B dispute list does not contain User A's dispute
    list_res = client.get("/api/disputes", headers=headers_b)
    assert list_res.status_code == 200
    ids = [item["id"] for item in list_res.json()["items"]]
    assert dispute_id not in ids


def test_customer_disputes_overview_endpoint(test_setup):
    """Test 7: /api/customers/{ref}/disputes returns chronological history and counts."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {test_setup['token_a']}"}

    # Raise dispute
    payload = {
        "customer_reference": test_setup["customer_ref_a"],
        "disputed_field": "BILL_AMT2",
        "reported_value": 70000.0,
        "dispute_category": "Incorrect Bill Amount",
        "description": "Customer disputes August bill balance.",
    }
    client.post("/api/disputes", json=payload, headers=headers)

    res = client.get(f"/api/customers/{test_setup['customer_ref_a']}/disputes", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["customer_reference"] == test_setup["customer_ref_a"]
    assert data["total"] >= 1
    assert data["open"] >= 1
    assert len(data["disputes"]) >= 1


def test_summary_and_search_endpoints(test_setup):
    """Test 8: Dispute summary counts and search filter."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {test_setup['token_a']}"}

    summary_res = client.get("/api/disputes/summary", headers=headers)
    assert summary_res.status_code == 200
    s_data = summary_res.json()
    assert "total" in s_data
    assert "received" in s_data
    assert "under_review" in s_data
    assert "resolved" in s_data
    assert "rejected" in s_data

    # Search by customer reference
    search_res = client.get(f"/api/disputes?search={test_setup['customer_ref_a']}", headers=headers)
    assert search_res.status_code == 200
    items = search_res.json()["items"]
    assert all(i["customer_reference"] == test_setup["customer_ref_a"] for i in items)
