"""Single prediction + customer record management."""
import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.config import get_settings
from app.dependencies import get_current_user, get_model
from app.ml.feature_engineering import ENGINEERED_FEATURES, RAW_FEATURES
from app.ml.model_loader import LoadedModel
from app.models import Prediction, User
from app.schemas import CustomerInput, PredictionOut, PredictionPage
from app.services.analytics_service import scoped
from app.utils.timezones import DEFAULT_TZ, resolve_tz
from app.services.audit_service import log_activity
from app.services.prediction_service import build_prediction, get_or_create_model_version, predict_rows
from app.services.rate_limit_service import enforce_rate_limits

router = APIRouter(prefix="/api", tags=["predictions"])


def to_out(p: Prediction) -> PredictionOut:
    out = PredictionOut.model_validate(p)
    if p.model_version:
        out.model_name, out.model_version_label = p.model_version.model_name, p.model_version.model_version
    return out


def owned_prediction(db: Session, user: User, prediction_id: int) -> Prediction:
    p = db.get(Prediction, prediction_id)
    if p is None or p.user_id != user.id:  # same 404 either way: don't reveal other users' ids
        raise HTTPException(status_code=404, detail="Prediction not found.")
    return p


@router.post("/predict", response_model=PredictionOut, status_code=201)
def predict(body: CustomerInput, request: Request, user: User = Depends(get_current_user),
            model: LoadedModel = Depends(get_model), db: Session = Depends(get_db)):
    settings = get_settings()
    enforce_rate_limits(request, [
        ("user", f"prediction:user:{user.id}", 60, settings.PREDICTION_PER_USER_PER_MINUTE),
        ("ip", "prediction", 60, settings.PREDICTION_PER_IP_PER_MINUTE),
    ], db=db)
    raw = body.model_dump()
    result = predict_rows(model, [raw])[0]
    mv = get_or_create_model_version(db, model)
    pred = build_prediction(user, model, mv, raw, result, body.customer_reference)
    db.add(pred)
    db.commit()
    db.refresh(pred)
    log_activity(db, user.id, "PREDICTION_CREATED", pred.customer_reference,
                 {"prediction_id": pred.id, "predicted_class": pred.predicted_class, "risk": pred.risk_category})
    return to_out(pred)


def _filtered(user, search, predicted_class, risk_category, min_prob, max_prob, start, end, bulk_upload_id,
              tz=DEFAULT_TZ):
    q = scoped(select(Prediction), user.id, start, end, tz)
    if search:
        q = q.where(Prediction.customer_reference.ilike(f"%{search.strip()}%"))
    if predicted_class is not None:
        q = q.where(Prediction.predicted_class == predicted_class)
    if risk_category:
        q = q.where(Prediction.risk_category == risk_category)
    if min_prob is not None:
        q = q.where(Prediction.default_probability >= min_prob)
    if max_prob is not None:
        q = q.where(Prediction.default_probability <= max_prob)
    if bulk_upload_id is not None:
        q = q.where(Prediction.bulk_upload_id == bulk_upload_id)
    return q


@router.get("/predictions", response_model=PredictionPage)
def list_predictions(
    search: str | None = Query(None, max_length=64),
    predicted_class: int | None = Query(None, ge=0, le=1),
    risk_category: str | None = Query(None, pattern="^(Low|Medium|High)$"),
    min_prob: float | None = Query(None, ge=0, le=1),
    max_prob: float | None = Query(None, ge=0, le=1),
    start: date | None = None, end: date | None = None,
    bulk_upload_id: int | None = None,
    sort: str = Query("created_at", pattern="^(created_at|probability)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    tz: str | None = Query(None, description="IANA time zone for start/end (default Asia/Kolkata)"),
    latest_only: bool = Query(False, description="v1.2: only the newest record per customer reference"),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    q = _filtered(user, search, predicted_class, risk_category, min_prob, max_prob, start, end, bulk_upload_id,
                  resolve_tz(tz))
    if latest_only:
        ranked = select(Prediction.id, func.row_number().over(
            partition_by=Prediction.customer_reference,
            order_by=(Prediction.created_at.desc(), Prediction.id.desc())).label("rn")
        ).where(Prediction.user_id == user.id).subquery()
        q = q.where(Prediction.id.in_(select(ranked.c.id).where(ranked.c.rn == 1)))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    col = Prediction.created_at if sort == "created_at" else Prediction.default_probability
    q = q.order_by(desc(col) if order == "desc" else asc(col), desc(Prediction.id))
    items = db.scalars(q.offset((page - 1) * page_size).limit(page_size)).unique().all()
    page_out = PredictionPage(items=items, total=total, page=page, page_size=page_size)
    if latest_only and items:
        counts = dict(db.execute(select(Prediction.customer_reference, func.count()).where(
            Prediction.user_id == user.id, Prediction.customer_reference.in_({i.customer_reference for i in items})
        ).group_by(Prediction.customer_reference)).all())
        for it in page_out.items:
            it.reference_record_count = counts.get(it.customer_reference)
    return page_out


@router.get("/predictions/export")
def export_predictions(ids: str | None = Query(None, description="Comma-separated ids; omit for all"),
                       bulk_upload_id: int | None = None,
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(Prediction).where(Prediction.user_id == user.id)
    if ids:
        try:
            id_list = [int(i) for i in ids.split(",") if i.strip()]
        except ValueError:
            raise HTTPException(status_code=422, detail="ids must be comma-separated integers.")
        q = q.where(Prediction.id.in_(id_list))
    if bulk_upload_id is not None:
        q = q.where(Prediction.bulk_upload_id == bulk_upload_id)
    rows = db.scalars(q.order_by(Prediction.id)).unique().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["customer_reference", *RAW_FEATURES, *ENGINEERED_FEATURES, "default_probability",
                "predicted_class", "risk_category", "threshold_used", "model_version", "created_at"])
    for p in rows:
        w.writerow([p.customer_reference, *[p.original_input_data[c] for c in RAW_FEATURES],
                    *[p.engineered_features.get(c) for c in ENGINEERED_FEATURES],
                    f"{p.default_probability:.6f}", p.predicted_class, p.risk_category, p.threshold_used,
                    p.model_version.model_version if p.model_version else "", p.created_at.isoformat()])
    log_activity(db, user.id, "EXPORT_CSV", None, {"records": len(rows), "bulk_upload_id": bulk_upload_id})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="nextpay_predictions.csv"'})


# Fields compared side by side; "higher_is_riskier" drives difference highlighting in the UI.
COMPARE_FIELDS = [
    ("original_input_data", k) for k in RAW_FEATURES
] + [("engineered_features", k) for k in ENGINEERED_FEATURES]


@router.get("/predictions/compare")
def compare_predictions(ids: str = Query(..., description="Exactly two comma-separated prediction ids"),
                        user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Side-by-side comparison of two STORED prediction records owned by the caller.
    No new prediction is made. Returns 404 if either record is missing or belongs to someone else."""
    try:
        id_list = [int(i) for i in ids.split(",") if i.strip()]
    except ValueError:
        raise HTTPException(status_code=422, detail="ids must be comma-separated integers.")
    if len(id_list) != 2 or id_list[0] == id_list[1]:
        raise HTTPException(status_code=422, detail="Select exactly two different records to compare.")
    records = [owned_prediction(db, user, i) for i in id_list]

    def record_position(p: Prediction) -> dict:
        same_ref = db.scalars(select(Prediction.id).where(
            Prediction.user_id == user.id, Prediction.customer_reference == p.customer_reference
        ).order_by(Prediction.created_at, Prediction.id)).all()
        return {"index": same_ref.index(p.id) + 1, "count": len(same_ref)}

    a, b = records
    differences = [
        key for source, key in COMPARE_FIELDS
        if getattr(a, source).get(key) != getattr(b, source).get(key)
    ] + [k for k in ("predicted_class", "risk_category", "threshold_used") if getattr(a, k) != getattr(b, k)]
    log_activity(db, user.id, "CUSTOMER_COMPARED", f"{a.id},{b.id}",
                 {"prediction_ids": [a.id, b.id]})  # ids only - no customer financial data
    return {
        "customers": [{**to_out(p).model_dump(), "reference_record": record_position(p)} for p in records],
        "probability_difference": b.default_probability - a.default_probability,
        "differences": differences,
    }


@router.get("/predictions/{prediction_id}", response_model=PredictionOut)
def get_prediction(prediction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return to_out(owned_prediction(db, user, prediction_id))


@router.post("/predictions/{prediction_id}/explain", response_model=PredictionOut)
def explain_prediction(prediction_id: int, user: User = Depends(get_current_user),
                       model: LoadedModel = Depends(get_model), db: Session = Depends(get_db)):
    """Computes SHAP for a record that has none yet (bulk records). Only allowed if the record
    was produced by the currently loaded artifact, so the explanation matches the prediction."""
    p = owned_prediction(db, user, prediction_id)
    if p.explanation is None:
        if p.model_version.artifact_checksum != model.checksum:
            raise HTTPException(status_code=409, detail="Record was produced by a different model version.")
        result = predict_rows(model, [p.original_input_data])[0]
        p.explanation = result["explanation"]
        db.commit()
    return to_out(p)


@router.delete("/predictions/{prediction_id}", status_code=204)
def delete_prediction(prediction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = owned_prediction(db, user, prediction_id)
    ref = p.customer_reference
    db.delete(p)
    db.commit()
    log_activity(db, user.id, "RECORD_DELETED", ref, {"prediction_id": prediction_id})
