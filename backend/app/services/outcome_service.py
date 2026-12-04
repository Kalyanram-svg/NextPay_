"""Actual Outcome Tracking (v1.2).

Outcomes are recorded manually by the record's owner. Nothing here verifies payments automatically.
The stored prediction (probability, class, risk, threshold) is never modified.
"""
from datetime import datetime, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import Prediction, PredictionOutcome
from app.services.analytics_service import scoped
from app.utils.timezones import DEFAULT_TZ

OUTCOMES = ("PENDING", "DEFAULTED", "PAID")
LABELS = {"PENDING": "Pending", "DEFAULTED": "Actually defaulted", "PAID": "Paid successfully"}


def outcome_for(db: Session, prediction_id: int) -> PredictionOutcome | None:
    return db.scalar(select(PredictionOutcome).where(PredictionOutcome.prediction_id == prediction_id))


def outcome_out(p: Prediction, o: PredictionOutcome | None) -> dict:
    status = o.outcome if o else "PENDING"
    return {
        "prediction_id": p.id, "customer_reference": p.customer_reference, "prediction_date": p.created_at,
        "predicted_class": p.predicted_class, "default_probability": p.default_probability,
        "risk_category": p.risk_category, "actual_outcome": status, "actual_outcome_label": LABELS[status],
        "note": o.note if o else None, "last_updated": o.updated_at if o else None, "recorded": o is not None,
        "prediction_correct": None if status == "PENDING" else (p.predicted_class == 1) == (status == "DEFAULTED"),
    }


def set_outcome(db: Session, p: Prediction, user_id: int, outcome: str, note: str | None) -> PredictionOutcome:
    o = outcome_for(db, p.id)
    if o is None:
        o = PredictionOutcome(prediction_id=p.id, outcome=outcome, note=note, updated_by=user_id)
        db.add(o)
    else:
        o.outcome, o.note, o.updated_by = outcome, note, user_id
        o.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(o)
    return o


def summary(db: Session, user_id: int | None = None, start=None, end=None, tz: str = DEFAULT_TZ) -> dict:
    """Accuracy uses ONLY verified records (DEFAULTED/PAID). Pending records are counted but excluded."""
    status = func.coalesce(PredictionOutcome.outcome, "PENDING")
    defaulted = status == "DEFAULTED"
    paid = status == "PAID"
    q = scoped(select(
        func.count(Prediction.id),
        func.coalesce(func.sum(case((defaulted, 1), else_=0)), 0),
        func.coalesce(func.sum(case((paid, 1), else_=0)), 0),
        func.coalesce(func.sum(case(((Prediction.predicted_class == 1) & defaulted, 1), else_=0)), 0),  # TP
        func.coalesce(func.sum(case(((Prediction.predicted_class == 1) & paid, 1), else_=0)), 0),       # FP
        func.coalesce(func.sum(case(((Prediction.predicted_class == 0) & defaulted, 1), else_=0)), 0),  # FN
        func.coalesce(func.sum(case(((Prediction.predicted_class == 0) & paid, 1), else_=0)), 0),       # TN
    ).select_from(Prediction).outerjoin(PredictionOutcome, PredictionOutcome.prediction_id == Prediction.id),
        user_id, start, end, tz)
    total, n_def, n_paid, tp, fp, fn, tn = (int(x or 0) for x in db.execute(q).one())
    verified = n_def + n_paid
    correct = tp + tn
    return {
        "total_predictions": total, "pending": total - verified, "verified": verified,
        "actual_defaults": n_def, "successful_payments": n_paid,
        "correct": correct, "incorrect": verified - correct,
        "verified_accuracy": correct / verified if verified else None,
        "breakdown": {"true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn},
        "note": "Accuracy is calculated only from records with a verified actual outcome. Pending records are excluded. "
                "Outcomes are entered manually by users; they are not verified against bank records.",
    }

