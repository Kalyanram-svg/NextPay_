"""Runs customers through the saved pipeline and stores the results."""
import logging
import secrets
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.ml.feature_engineering import RAW_FEATURES, build_model_input, engineered_dict
from app.ml.model_loader import LoadedModel
from app.models import ModelVersion, Prediction, User

logger = logging.getLogger("creditshield.prediction")
TOP_CONTRIBUTIONS = 8


def new_reference() -> str:
    return f"CS-{datetime.now(timezone.utc):%Y%m%d}-{secrets.token_hex(3).upper()}"


def user_risk_bands(user: User) -> tuple[float, float]:
    s = get_settings()
    cfg = user.settings or {}
    return float(cfg.get("risk_low_max", s.DEFAULT_RISK_LOW_MAX)), float(cfg.get("risk_medium_max", s.DEFAULT_RISK_MEDIUM_MAX))


def user_threshold(user: User, model: LoadedModel) -> float:
    """Saved artifact threshold unless the user explicitly set an override."""
    override = (user.settings or {}).get("threshold_override")
    return float(override) if override is not None else model.threshold


def risk_category(prob: float, low_max: float, medium_max: float) -> str:
    """Risk bands are presentation only - they never change predicted_class."""
    if prob < low_max:
        return "Low"
    if prob < medium_max:
        return "Medium"
    return "High"


def get_or_create_model_version(db: Session, model: LoadedModel) -> ModelVersion:
    mv = db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == model.checksum))
    if mv is None:
        mv = ModelVersion(
            model_name=f"{model.estimator_name} + SMOTENC",
            model_version=get_settings().MODEL_VERSION,
            artifact_filename=model.artifact_path.name,
            artifact_checksum=model.checksum,
            threshold=model.threshold,
            meta=model.metadata,
        )
        db.add(mv)
        db.commit()
        from app.services.audit_service import log_activity
        log_activity(db, None, "MODEL_VERSION_REGISTERED", mv.id,
                     {"model_name": mv.model_name, "checksum": mv.artifact_checksum[:12]})
    return mv


def predict_rows(model: LoadedModel, rows: list[dict], with_explanations: bool = True) -> list[dict]:
    """Pure inference: list of validated raw-input dicts -> results. No DB access."""
    raw = pd.DataFrame(rows)[RAW_FEATURES]
    X = build_model_input(raw, model.feature_names)
    probs = model.predict_proba_default(X)
    explanations = [None] * len(rows)
    if with_explanations:
        try:
            explanations = model.explain(X)
            for e in explanations:
                e["contributions"] = e["contributions"][:TOP_CONTRIBUTIONS]
        except Exception:  # SHAP is optional; never block a prediction on it
            logger.exception("SHAP explanation failed")
    return [
        {"probability": float(p), "engineered": engineered_dict(X, i), "explanation": explanations[i]}
        for i, p in enumerate(probs)
    ]


def build_prediction(user: User, model: LoadedModel, mv: ModelVersion, raw: dict, result: dict,
                     reference: str | None, bulk_upload_id: int | None = None) -> Prediction:
    threshold = user_threshold(user, model)
    low, med = user_risk_bands(user)
    prob = result["probability"]
    return Prediction(
        user_id=user.id,
        customer_reference=reference or new_reference(),
        original_input_data={k: int(raw[k]) for k in RAW_FEATURES},
        engineered_features=result["engineered"],
        explanation=result["explanation"],
        default_probability=prob,
        predicted_class=int(prob >= threshold),
        risk_category=risk_category(prob, low, med),
        threshold_used=threshold,
        model_version_id=mv.id,
        bulk_upload_id=bulk_upload_id,
    )
