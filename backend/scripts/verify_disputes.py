"""Verification script for Customer Credit Data Dispute Officer and Credit Data Dispute Tracker.
Runs non-destructively against the NextPay database with proper cleanup.
"""
import hashlib
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.database import SessionLocal
from app.main import app
from app.models import CustomerDataDispute, Prediction, User
from app.security import create_access_token, hash_password


def run_checks():
    print("=" * 60)
    print("NextPay - Dispute Tracker & Dispute Officer Verification")
    print("=" * 60)

    # 1. Check ML Artifacts
    print("\n[Check 1/6] Verifying Protected ML Artifacts SHA-256 Checksums...")
    checksum_file = BACKEND_DIR / "original_ml_files" / "ORIGINAL_SHA256.txt"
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
    print("✓ All 5 protected ML files match ORIGINAL_SHA256.txt exactly!")

    # 2. Database Connection and Test Setup
    print("\n[Check 2/6] Initializing Test Stakeholder & Prediction...")
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "nextpay-demo@local.invalid"))
        if not user:
            user = db.scalar(select(User).order_by(User.id))
        assert user is not None, "At least one active user required in database"

        ref = "DSP-VERIFY-CUST-01"
        test_pred = db.scalar(select(Prediction).where(Prediction.customer_reference == ref))
        if not test_pred:
            mv_id = db.scalar(select(text("id FROM model_versions LIMIT 1"))) or 1
            test_pred = Prediction(
                user_id=user.id,
                customer_reference=ref,
                original_input_data={
                    "LIMIT_BAL": 120000,
                    "SEX": 2,
                    "EDUCATION": 1,
                    "MARRIAGE": 2,
                    "AGE": 29,
                    "PAY_0": 1,
                    "PAY_2": 0,
                    "PAY_3": 0,
                    "PAY_4": 0,
                    "PAY_5": 0,
                    "PAY_6": 0,
                    "BILL_AMT1": 95000,
                    "BILL_AMT2": 90000,
                    "BILL_AMT3": 85000,
                    "BILL_AMT4": 80000,
                    "BILL_AMT5": 75000,
                    "BILL_AMT6": 70000,
                    "PAY_AMT1": 5000,
                    "PAY_AMT2": 5000,
                    "PAY_AMT3": 5000,
                    "PAY_AMT4": 5000,
                    "PAY_AMT5": 5000,
                    "PAY_AMT6": 5000,
                },
                engineered_features={"AVG_BILL_AMT": 82500.0},
                default_probability=0.342,
                predicted_class=0,
                risk_category="Medium",
                threshold_used=0.5,
                model_version_id=mv_id,
            )
            db.add(test_pred)
            db.commit()
            db.refresh(test_pred)
        print(f"✓ Test customer prediction ready: {ref} (Original BILL_AMT1 = NT$ 95,000)")

        token, _ = create_access_token(user.id)
        client = TestClient(app)
        headers = {"Authorization": f"Bearer {token}"}

        # 3. Create Dispute and Verify Original Data Preservation
        print("\n[Check 3/6] Testing Dispute Creation & Original Data Preservation...")
        create_payload = {
            "customer_reference": ref,
            "prediction_id": test_pred.id,
            "disputed_field": "BILL_AMT1",
            "reported_value": 65000.0,
            "dispute_category": "Incorrect Bill Amount",
            "description": "Customer provided counter statement showing NT$ 30,000 credit adjustment in Sept.",
        }
        res = client.post("/api/disputes", json=create_payload, headers=headers)
        assert res.status_code == 201, res.text
        dispute_data = res.json()
        dsp_id = dispute_data["id"]
        assert dispute_data["status"] == "Received"
        assert dispute_data["original_value"] == 95000.0
        assert dispute_data["reported_value"] == 65000.0
        print(f"✓ Dispute DSP-{dsp_id:04d} created with status 'Received'")

        # Confirm original prediction was not changed
        db.expire_all()
        refreshed_pred = db.get(Prediction, test_pred.id)
        assert refreshed_pred.original_input_data["BILL_AMT1"] == 95000, "Original prediction was modified!"
        assert refreshed_pred.default_probability == 0.342
        print("✓ Verified: Original customer financial data remains strictly unchanged!")

        # 4. Status Lifecycle: Received -> Under Review -> Resolved
        print("\n[Check 4/6] Testing Dispute Status Transition & Investigation Workbench...")
        # Step 4a: Move to Under Review
        p1 = client.patch(
            f"/api/disputes/{dsp_id}",
            json={
                "status": "Under Review",
                "review_notes": "Officer investigating credit adjustment slip with billing ops.",
            },
            headers=headers,
        )
        assert p1.status_code == 200
        assert p1.json()["status"] == "Under Review"
        print("✓ Transitioned to 'Under Review' with investigation notes recorded")

        # Step 4b: Resolve Dispute with verified value
        p2 = client.patch(
            f"/api/disputes/{dsp_id}",
            json={
                "status": "Resolved",
                "review_notes": "Verified credit adjustment of NT$ 30,000 via core billing records.",
                "verified_value": 65000.0,
            },
            headers=headers,
        )
        assert p2.status_code == 200
        resolved_data = p2.json()
        assert resolved_data["status"] == "Resolved"
        assert resolved_data["verified_value"] == 65000.0
        assert resolved_data["resolved_at"] is not None
        print("✓ Dispute concluded as 'Resolved' with verified correction value recorded")

        # 5. Customer Profile Integration and Summary Endpoints
        print("\n[Check 5/6] Testing Customer Profile Dispute Integration & Summary...")
        cust_res = client.get(f"/api/customers/{ref}/disputes", headers=headers)
        assert cust_res.status_code == 200
        c_data = cust_res.json()
        assert c_data["customer_reference"] == ref
        assert c_data["total"] >= 1
        assert c_data["resolved"] >= 1
        print(f"✓ Customer profile disputes returned: {c_data['total']} total, {c_data['resolved']} resolved")

        sum_res = client.get("/api/disputes/summary", headers=headers)
        assert sum_res.status_code == 200
        print(f"✓ Dispute summary counts: {sum_res.json()}")

        # 6. Cleanup Verification Data
        print("\n[Check 6/6] Cleaning up temporary test dispute records...")
        db.execute(text("DELETE FROM customer_data_disputes WHERE customer_reference = :ref"), {"ref": ref})
        db.execute(text("DELETE FROM predictions WHERE customer_reference = :ref"), {"ref": ref})
        db.commit()
        print("✓ Cleanup completed.")

        print("\n" + "=" * 60)
        print("ALL 6 VERIFICATION CHECKS PASSED WITH ZERO DISCREPANCIES!")
        print("=" * 60)

    finally:
        db.close()


if __name__ == "__main__":
    run_checks()
