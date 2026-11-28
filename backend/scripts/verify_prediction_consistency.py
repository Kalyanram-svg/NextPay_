"""Read-only regression check: re-score every stored prediction with the unchanged, verified model.

For each stored record it recomputes, from the stored 23 inputs:
  * the engineered features (must equal the stored ones),
  * the default probability (must match within TOLERANCE),
  * the class at the record's own threshold_used (must equal the stored predicted_class).
The database session is opened READ ONLY, so records, timestamps and model versions cannot change.
Discrepancies are reported, never corrected. Exit code 0 = all consistent, 1 = discrepancies, 2 = cannot run.

Usage (backend folder, venv active):  python scripts/verify_prediction_consistency.py [--user-email someone@x]
"""
import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import select, text  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.ml.model_loader import load_model  # noqa: E402
from app.models import Prediction, User  # noqa: E402
from app.services.integrity_service import verify_artifact  # noqa: E402
from app.services.prediction_service import predict_rows  # noqa: E402

TOLERANCE = 1e-9
BATCH = 500


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(float(a), float(b), rel_tol=0, abs_tol=1e-9)


def check(db, model, user_email: str | None = None) -> dict:
    q = select(Prediction).order_by(Prediction.id)
    if user_email:
        q = q.join(User, User.id == Prediction.user_id).where(User.email == user_email.lower())
    records = db.scalars(q).unique().all()
    issues, max_diff = [], 0.0
    for start in range(0, len(records), BATCH):
        batch = records[start:start + BATCH]
        results = predict_rows(model, [r.original_input_data for r in batch], with_explanations=False)
        for rec, res in zip(batch, results):
            diff = abs(res["probability"] - rec.default_probability)
            max_diff = max(max_diff, diff)
            problems = []
            if diff > TOLERANCE:
                problems.append(f"probability stored {rec.default_probability:.12f} vs recomputed {res['probability']:.12f}")
            if int(res["probability"] >= rec.threshold_used) != rec.predicted_class:
                problems.append(f"class at threshold {rec.threshold_used} differs from stored {rec.predicted_class}")
            bad = [k for k, v in res["engineered"].items() if not _same(v, rec.engineered_features.get(k))]
            if bad:
                problems.append(f"engineered features differ: {', '.join(bad)}")
            if rec.model_version.artifact_checksum != model.checksum:
                problems.append("record was produced by a different model version (not comparable)")
            if problems:
                issues.append({"id": rec.id, "reference": rec.customer_reference, "problems": problems})
    return {"checked": len(records), "consistent": len(records) - len(issues), "issues": issues,
            "max_abs_difference": max_diff, "tolerance": TOLERANCE}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user-email", help="Only check one user's records")
    args = parser.parse_args(argv)
    s = get_settings()
    path = s.resolve(s.MODEL_PATH)
    integrity = verify_artifact(path, s.EXPECTED_MODEL_SHA256)
    if not integrity["verified"]:
        print(f"Cannot run: {integrity['message']}", file=sys.stderr)
        return 2
    model = load_model(path)
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION READ ONLY"))
        result = check(db, model, args.user_email)
        db.rollback()
    print(f"Model {model.estimator_name} ({model.checksum[:12]}...) verified against EXPECTED_MODEL_SHA256.")
    print(f"Checked {result['checked']} stored predictions: {result['consistent']} consistent, {len(result['issues'])} with discrepancies.")
    print(f"Largest absolute probability difference: {result['max_abs_difference']:.3e} (tolerance {TOLERANCE:g}).")
    for issue in result["issues"]:
        print(f"  #{issue['id']} {issue['reference']}: " + "; ".join(issue["problems"]))
    return 0 if not result["issues"] else 1


if __name__ == "__main__":
    sys.exit(main())
