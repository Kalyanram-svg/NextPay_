"""v1.2 endpoints: suggestions, what-if simulation, prediction history, actual outcomes,
outcome analytics, bulk CSV preview and the Customer Risk Summary PDF.

None of these modify the ML model or the prediction service; the simulator calls the SAME
prediction function (`predict_rows`) as POST /api/predict but stores nothing.
"""
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user, get_model
from app.ml.feature_engineering import RAW_FEATURES
from app.ml.model_loader import LoadedModel
from app.models import Prediction, User
from app.routes.analytics import Range
from app.routes.prediction import owned_prediction
from app.schemas import CustomerInput
from app.services import outcome_service
from app.services.audit_service import log_activity
from app.services.csv_preview_service import preview_csv
from app.services.prediction_service import predict_rows, risk_category, user_risk_bands, user_threshold
from app.services.risk_summary_report import customer_risk_summary
from app.services.suggestion_service import suggestions_for
from app.utils.timezones import resolve_tz

router = APIRouter(prefix="/api", tags=["v1.2"])


# ---------------------------------------------------------------- suggestions
@router.get("/predictions/{prediction_id}/suggestions")
def get_suggestions(prediction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = owned_prediction(db, user, prediction_id)
    return suggestions_for(p.original_input_data, p.engineered_features)


# ---------------------------------------------------------------- history
def history_for(db: Session, user: User, p: Prediction) -> list[dict]:
    """All of THIS user's records with the SAME customer reference, oldest first."""
    rows = db.scalars(select(Prediction).where(Prediction.user_id == user.id,
                                               Prediction.customer_reference == p.customer_reference)
                      .order_by(Prediction.created_at, Prediction.id)).unique().all()
    out = []
    for r in rows:
        o = outcome_service.outcome_for(db, r.id)
        out.append({"id": r.id, "created_at": r.created_at, "default_probability": r.default_probability,
                    "risk_category": r.risk_category, "predicted_class": r.predicted_class,
                    "threshold_used": r.threshold_used, "bulk_upload_id": r.bulk_upload_id,
                    "actual_outcome": o.outcome if o else "PENDING", "is_current": r.id == p.id})
    return out


@router.get("/predictions/{prediction_id}/history")
def get_history(prediction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = owned_prediction(db, user, prediction_id)
    return {"customer_reference": p.customer_reference, "records": history_for(db, user, p)}


# ---------------------------------------------------------------- actual outcomes
class OutcomeUpdate(BaseModel):
    outcome: Literal["PENDING", "DEFAULTED", "PAID"]
    note: str | None = Field(default=None, max_length=200)


@router.get("/predictions/{prediction_id}/outcome")
def get_outcome(prediction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = owned_prediction(db, user, prediction_id)
    return outcome_service.outcome_out(p, outcome_service.outcome_for(db, p.id))


@router.put("/predictions/{prediction_id}/outcome")
def update_outcome(prediction_id: int, body: OutcomeUpdate, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Only the record's owner may record its outcome. The prediction itself is never changed."""
    p = owned_prediction(db, user, prediction_id)
    previous = outcome_service.outcome_for(db, p.id)
    before = previous.outcome if previous else "PENDING"
    o = outcome_service.set_outcome(db, p, user.id, body.outcome, (body.note or "").strip() or None)
    log_activity(db, user.id, "OUTCOME_UPDATED", p.customer_reference,
                 {"prediction_id": p.id, "previous": before, "outcome": body.outcome})
    return outcome_service.outcome_out(p, o)


@router.get("/analytics/outcomes")
def outcome_summary(r: Range = Depends(), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return outcome_service.summary(db, user.id, *r.args)


# ---------------------------------------------------------------- what-if simulation
class SimulationRequest(BaseModel):
    prediction_id: int
    inputs: CustomerInput  # same validation rules as POST /api/predict


@router.post("/predict/simulate")
def simulate(body: SimulationRequest, user: User = Depends(get_current_user),
             model: LoadedModel = Depends(get_model), db: Session = Depends(get_db)):
    """What-if: runs the modified inputs through the existing, verified model and returns the result.
    NOTHING is stored - no prediction record, no change to the original inputs."""
    original = owned_prediction(db, user, body.prediction_id)
    new_inputs = {k: getattr(body.inputs, k) for k in RAW_FEATURES}
    result = predict_rows(model, [new_inputs], with_explanations=False)[0]
    threshold = user_threshold(user, model)
    low, med = user_risk_bands(user)
    prob = result["probability"]
    changed = [{"field": k, "original": original.original_input_data[k], "simulated": new_inputs[k]}
               for k in RAW_FEATURES if original.original_input_data[k] != new_inputs[k]]
    log_activity(db, user.id, "SIMULATION_RUN", original.customer_reference,
                 {"prediction_id": original.id, "changed_fields": [c["field"] for c in changed]})  # names only, no values
    return {
        "simulated": True, "stored": False,
        "original": {"prediction_id": original.id, "default_probability": original.default_probability,
                     "predicted_class": original.predicted_class, "risk_category": original.risk_category,
                     "threshold_used": original.threshold_used, "created_at": original.created_at},
        "simulation": {"default_probability": prob, "predicted_class": int(prob >= threshold),
                       "risk_category": risk_category(prob, low, med), "threshold_used": threshold},
        "probability_change": prob - original.default_probability,
        "changed_fields": changed,
        "note": "Simulated prediction from the existing model. It is not saved and does not change the customer's record.",
    }


# ---------------------------------------------------------------- bulk CSV preview
@router.post("/predict/bulk/preview")
async def bulk_preview(file: UploadFile = File(...), user: User = Depends(get_current_user)):
    """Checks a CSV with the same rules as the real upload. Nothing is predicted or stored."""
    settings = get_settings()
    name = (file.filename or "")[:255]
    if not name.lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Please choose a .csv file.")
    limit = int(settings.BULK_MAX_FILE_MB * 1024 * 1024)
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=413, detail=f"File exceeds the {settings.BULK_MAX_FILE_MB:g} MB limit.")
    return preview_csv(name, content, settings.BULK_MAX_ROWS)


# ---------------------------------------------------------------- Customer Risk Summary PDF
@router.get("/reports/customer/{prediction_id}/summary")
def risk_summary_pdf(prediction_id: int, request: Request, tz: str | None = None,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = owned_prediction(db, user, prediction_id)
    explanation = p.explanation
    if explanation is None:  # bulk records: compute SHAP for the report only if the same verified model is loaded
        explanation = _explain_without_storing(p, getattr(request.app.state, "model", None))
    pdf = customer_risk_summary(
        p, history_for(db, user, p), outcome_service.outcome_out(p, outcome_service.outcome_for(db, p.id)),
        suggestions_for(p.original_input_data, p.engineered_features), explanation, resolve_tz(tz))
    log_activity(db, user.id, "REPORT_GENERATED", p.customer_reference, {"type": "customer_risk_summary", "prediction_id": p.id})
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="nextpay_risk_summary_{p.customer_reference}.pdf"'})


def _explain_without_storing(p: Prediction, model: LoadedModel | None) -> dict | None:
    """Same SHAP computation as the existing explain endpoint, but the result is not saved."""
    if model is None or p.model_version is None or p.model_version.artifact_checksum != model.checksum:
        return None
    try:
        return predict_rows(model, [p.original_input_data])[0]["explanation"]
    except Exception:
        return None
