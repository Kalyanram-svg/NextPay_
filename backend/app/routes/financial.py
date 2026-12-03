"""NextPay financial analytics endpoints (shared public workspace). Read-only over stored records,
except the watchlist and anomaly review flags. No model calls, nothing written to predictions."""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_workspace_user_dep
from app.models import AnomalyReview, User
from app.routes.prediction import owned_prediction
from app.services import anomaly_service, watchlist_service
from app.services import financial_config as cfg
from app.services.audit_service import log_activity
from app.services.financial_service import financial_health, utilisation
from app.services.portfolio_service import DELAY_CATEGORIES, insights, latest_records
from app.services.profiling_service import REPAYMENT_PROFILES, TAGS, profile
from app.services.repayment_service import payment_trend

router = APIRouter(prefix="/api", tags=["financial analytics"])
SEVERITIES = (cfg.SEVERITY_INFO, cfg.SEVERITY_REVIEW, cfg.SEVERITY_SIGNIFICANT)


def _reviews(db: Session, prediction_ids: list[int]) -> dict:
    if not prediction_ids:
        return {}
    rows = db.scalars(
        select(AnomalyReview)
        .where(AnomalyReview.prediction_id.in_(prediction_ids))
        .order_by(AnomalyReview.reviewed_at.desc())
    ).all()
    out: dict = {}
    for r in rows:
        out.setdefault((r.prediction_id, r.anomaly_key), r.reviewed_at)
    return out


def _with_review(flags, prediction_id, reviews):
    for f in flags:
        at = reviews.get((prediction_id, f["key"]))
        f["review_status"] = "Reviewed" if at else "Not reviewed"
        f["reviewed_at"] = at
    return flags


# ---------------------------------------------------------------- one customer (features 1-5)
@router.get("/predictions/{prediction_id}/financial-analysis")
def financial_analysis(prediction_id: int, db: Session = Depends(get_db)):
    p = owned_prediction(db, prediction_id)
    d = p.original_input_data
    flags = _with_review(anomaly_service.detect(d), p.id, _reviews(db, [p.id]))
    return {
        "customer_reference": p.customer_reference,
        "period": cfg.OBSERVATION_PERIOD,
        "currency": "NT$",
        "prediction": {
            "id": p.id,
            "default_probability": p.default_probability,
            "risk_category": p.risk_category,
            "predicted_class": p.predicted_class,
            "created_at": p.created_at,
            "threshold_used": p.threshold_used,
        },
        "health": financial_health(d),
        "utilisation": utilisation(d),
        "trend": payment_trend(d),
        "profile": profile(d),
        "anomalies": flags,
        "watchlisted": watchlist_service.is_watched(db, p.customer_reference) is not None,
    }


# ---------------------------------------------------------------- anomaly monitor (feature 5)
@router.get("/financial/anomalies")
def anomaly_monitor(
    type: str | None = Query(None, pattern="^(" + "|".join(anomaly_service.TYPES) + ")$"),
    severity: str | None = None,
    review: str | None = Query(None, pattern="^(reviewed|not_reviewed)$"),
    db: Session = Depends(get_db),
):
    if severity and severity not in SEVERITIES:
        raise HTTPException(status_code=422, detail=f"severity must be one of {list(SEVERITIES)}")
    records = latest_records(db, None)
    reviews = _reviews(db, [p.id for p in records])
    flags = []
    for p in records:
        for f in _with_review(anomaly_service.detect(p.original_input_data), p.id, reviews):
            flags.append({**f, "customer_reference": p.customer_reference, "prediction_id": p.id})
    counts = {t: sum(1 for f in flags if f["type"] == t) for t in anomaly_service.TYPES}
    if type:
        flags = [f for f in flags if f["type"] == type]
    if severity:
        flags = [f for f in flags if f["severity"] == severity]
    if review:
        flags = [f for f in flags if (f["review_status"] == "Reviewed") == (review == "reviewed")]
    order = {cfg.SEVERITY_SIGNIFICANT: 0, cfg.SEVERITY_REVIEW: 1, cfg.SEVERITY_INFO: 2}
    flags.sort(key=lambda f: (order[f["severity"]], f["customer_reference"]))
    return {
        "customers_checked": len(records),
        "flagged_customers": len({f["customer_reference"] for f in flags}),
        "counts_by_type": counts,
        "types": anomaly_service.TYPES,
        "severities": SEVERITIES,
        "flags": flags,
        "message": None if flags else "No unusual financial behaviour detected in the available records.",
        "note": "Flags show unusual values compared with each customer's own records. They are not confirmed fraud.",
    }


class ReviewUpdate(BaseModel):
    prediction_id: int
    anomaly_key: str = Field(max_length=60)
    reviewed: bool


@router.put("/financial/anomalies/review")
def review_anomaly(
    body: ReviewUpdate,
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    p = owned_prediction(db, body.prediction_id)
    if body.anomaly_key not in {f["key"] for f in anomaly_service.detect(p.original_input_data)}:
        raise HTTPException(status_code=404, detail="This anomaly does not exist for the record.")
    existing = db.scalars(
        select(AnomalyReview).where(
            AnomalyReview.prediction_id == p.id,
            AnomalyReview.anomaly_key == body.anomaly_key,
        )
    ).all()
    changed = bool(body.reviewed) != bool(existing)
    if body.reviewed and not existing:
        db.add(AnomalyReview(user_id=user.id, prediction_id=p.id, anomaly_key=body.anomaly_key))
        db.commit()
    elif not body.reviewed and existing:
        for row in existing:
            db.delete(row)
        db.commit()
    if changed:  # repeating the same status is a no-op and is not logged again
        log_activity(
            db,
            user.id,
            "ANOMALY_REVIEWED",
            p.customer_reference,
            {"prediction_id": p.id, "anomaly": body.anomaly_key, "reviewed": body.reviewed},
        )
    return {
        "prediction_id": p.id,
        "anomaly_key": body.anomaly_key,
        "review_status": "Reviewed" if body.reviewed else "Not reviewed",
    }


# ---------------------------------------------------------------- portfolio (feature 7)
@router.get("/financial/portfolio")
def portfolio(
    risk_category: str | None = Query(None, pattern="^(Low|Medium|High)$"),
    profile_name: str | None = Query(None, alias="profile"),
    band: str | None = Query(None, pattern="^(Low|Moderate|High|Very high|N/A)$"),
    delay_category: str | None = Query(None, pattern="^(none|1-2|3\\+)$"),
    db: Session = Depends(get_db),
):
    if profile_name and profile_name not in REPAYMENT_PROFILES + TAGS:
        raise HTTPException(status_code=422, detail=f"profile must be one of {REPAYMENT_PROFILES + TAGS}")
    out = insights(db, None, risk_category, profile_name, band, delay_category)
    out["filter_options"] = {
        "profiles": REPAYMENT_PROFILES + TAGS,
        "bands": [n for _, n in cfg.UTILISATION_BANDS] + ["N/A"],
        "delay_categories": DELAY_CATEGORIES,
    }
    return out


# ---------------------------------------------------------------- watchlist (feature 6)
class WatchlistAdd(BaseModel):
    customer_reference: str = Field(min_length=1, max_length=64)


@router.get("/watchlist")
def get_watchlist(db: Session = Depends(get_db)):
    return {"items": watchlist_service.listing(db)}


@router.post("/watchlist", status_code=201)
def add_watchlist(
    body: WatchlistAdd,
    response: Response,
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    ref = body.customer_reference.strip()
    if watchlist_service.latest_for(db, ref) is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    entry, created = watchlist_service.add(db, user.id, ref)
    if created:
        log_activity(db, user.id, "WATCHLIST_ADDED", ref)
    else:
        response.status_code = 200
    return {"customer_reference": entry.customer_reference, "watchlisted_at": entry.created_at, "created": created}


@router.delete("/watchlist/{customer_reference}", status_code=204)
def remove_watchlist(
    customer_reference: str,
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    if not watchlist_service.remove(db, customer_reference):
        raise HTTPException(status_code=404, detail="Customer is not on your watchlist.")
    log_activity(db, user.id, "WATCHLIST_REMOVED", customer_reference)
