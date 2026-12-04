"""Health, model info, audit logs and settings."""
import json
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, func, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_model, get_workspace_user_dep, require_admin
from app.ml.feature_engineering import ENGINEERED_FEATURES, RAW_FEATURES
from app.ml.model_loader import LoadedModel
from app.models import BulkUpload, ModelVersion, Prediction, User
from app.schemas import RiskBands, ThresholdUpdate
from app.services import health_service, integrity_service
from app.services.audit_service import audit_query, log_activity
from app.services.prediction_service import user_risk_bands, user_threshold
from app.utils.timezones import resolve_tz

router = APIRouter(prefix="/api", tags=["system"])


def _db_status(db: Session) -> dict:
    try:
        db.execute(text("SELECT 1"))
        rev = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        return {"connected": True, "migration_revision": rev}
    except Exception:
        db.rollback()
        return {"connected": False, "migration_revision": None}


@router.get("/health")
def health(request: Request, db: Session = Depends(get_db)):
    """Public liveness/readiness check - exposes no secrets, paths, checksums or counts."""
    comps = health_service.components(request.app, db)
    model: LoadedModel | None = getattr(request.app.state, "model", None)
    healthy = (
        comps["database"]["status"] == "CONNECTED"
        and comps["artifact_integrity"]["status"] == "VERIFIED"
        and comps["prediction_service"]["status"] == "OPERATIONAL"
        and model is not None
    )
    return {
        "status": "ok" if healthy else "degraded",
        "model_loaded": model is not None,
        "model_error": None if model else "Model artifact failed to load; prediction is disabled.",
        "database_connected": comps["database"]["status"] == "CONNECTED",
        "components": comps,
        "drift_monitoring": "Not implemented. This application does not monitor model drift.",
    }


@router.get("/system/health")
def system_health(
    request: Request,
    user: User = Depends(get_workspace_user_dep),
    db: Session = Depends(get_db),
):
    """Consolidated health for the shared public workspace."""
    comps = health_service.components(request.app, db)
    model: LoadedModel | None = getattr(request.app.state, "model", None)
    integrity = getattr(request.app.state, "integrity", None) or {}
    active = db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == model.checksum)) if model else None
    trusted = (
        db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == integrity.get("expected_checksum")))
        if integrity.get("expected_checksum")
        else None
    )
    all_rows = db.execute(select(func.count(Prediction.id), func.max(Prediction.created_at))).one()
    return {
        "checked_at": datetime.now(timezone.utc),
        "components": comps,
        "active_model_version": f"{active.model_name} v{active.model_version}" if active else None,
        "thresholds": {
            "saved": model.threshold if model else None,
            "active_for_you": user_threshold(user, model) if model else None,
        },
        "last_model_verification": (trusted or active).last_verified_at if (trusted or active) else integrity.get("verified_at"),
        "last_verification_status": integrity.get("status"),
        "migration_revision": health_service.check_database(db)["migration_revision"],
        "your_predictions": {"total": all_rows[0], "last_prediction_at": all_rows[1]},
        "drift_monitoring": "Not implemented. This application does not monitor model drift.",
    }


@router.get("/system/status")
def system_status(request: Request, db: Session = Depends(get_db)):
    settings = get_settings()
    model: LoadedModel | None = getattr(request.app.state, "model", None)
    mv = db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == model.checksum)) if model else None
    last_pred = db.scalar(select(func.max(Prediction.created_at)))
    last_bulk = db.scalar(select(BulkUpload).order_by(desc(BulkUpload.created_at), desc(BulkUpload.id)).limit(1))
    return {
        "model_loaded": model is not None,
        "artifact_available": settings.resolve(settings.MODEL_PATH).exists(),
        "model_name": mv.model_name if mv else None,
        "model_version": mv.model_version if mv else None,
        "expected_feature_count": len(model.feature_names) if model else None,
        "saved_threshold": model.threshold if model else None,
        "database": _db_status(db),
        "total_predictions": db.scalar(select(func.count(Prediction.id))),
        "last_prediction_at": last_pred,
        "last_bulk_upload": {
            "id": last_bulk.id,
            "status": last_bulk.processing_status,
            "file_name": last_bulk.file_name,
            "created_at": last_bulk.created_at,
        }
        if last_bulk
        else None,
    }


@router.get("/model/info")
def model_info(model: LoadedModel = Depends(get_model), db: Session = Depends(get_db)):
    mv = db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == model.checksum))
    versions = db.scalars(select(ModelVersion).order_by(ModelVersion.id)).all()
    return {
        "model_name": mv.model_name if mv else model.estimator_name,
        "model_version": mv.model_version if mv else None,
        "model_version_id": mv.id if mv else None,
        "artifact_filename": model.artifact_path.name,
        "artifact_checksum": model.checksum,
        "saved_threshold": model.threshold,
        "feature_names": model.feature_names,
        "raw_features": RAW_FEATURES,
        "engineered_features": ENGINEERED_FEATURES,
        "num_cols": model.num_cols,
        "cat_cols": model.cat_cols,
        "metadata": model.metadata,
        "versions": [
            {
                "id": v.id,
                "model_name": v.model_name,
                "model_version": v.model_version,
                "artifact_filename": v.artifact_filename,
                "checksum": v.artifact_checksum[:12],
                "threshold": v.threshold,
                "created_at": v.created_at,
            }
            for v in versions
        ],
    }


def _version_out(v: ModelVersion, active_checksum: str | None, predictions: int) -> dict:
    return {
        "id": v.id,
        "model_name": v.model_name,
        "model_version": v.model_version,
        "artifact_filename": v.artifact_filename,
        "artifact_checksum": v.artifact_checksum,
        "sklearn_version": v.sklearn_version,
        "threshold": v.threshold,
        "registered_at": v.created_at,
        "last_verified_at": v.last_verified_at,
        "last_verification_status": v.last_verification_status,
        "active": v.artifact_checksum == active_checksum,
        "predictions_made": predictions,
        "metadata": {
            k: v.meta.get(k)
            for k in (
                "estimator_class",
                "estimator_params",
                "pipeline_steps",
                "resampling",
                "training_rows",
                "sklearn_version_runtime",
            )
        },
    }


@router.get("/model/versions")
def model_versions(request: Request, db: Session = Depends(get_db)):
    """Version history across the shared workspace."""
    model: LoadedModel | None = getattr(request.app.state, "model", None)
    active = model.checksum if model else None
    counts = dict(db.execute(select(Prediction.model_version_id, func.count()).group_by(Prediction.model_version_id)).all())
    versions = db.scalars(select(ModelVersion).order_by(desc(ModelVersion.created_at), desc(ModelVersion.id))).all()
    return {
        "active_version_id": next((v.id for v in versions if v.artifact_checksum == active), None),
        "versions": [_version_out(v, active, counts.get(v.id, 0)) for v in versions],
    }


@router.get("/model/integrity")
def model_integrity(request: Request, db: Session = Depends(get_db)):
    """Re-hashes the artifact on disk and compares with EXPECTED_MODEL_SHA256."""
    result = integrity_service.recheck(request.app, db)
    model = getattr(request.app.state, "model", None)
    return {
        **result,
        "model_loaded": model is not None,
        "model_error": None if model else getattr(request.app.state, "model_error", None),
    }


@router.get("/model/metrics")
def model_metrics():
    path = get_settings().resolve(get_settings().METRICS_PATH)
    if not path.exists():
        raise HTTPException(status_code=404, detail="model_metrics.json not found. Run scripts/build_artifacts.py.")
    return json.loads(path.read_text())


@router.get("/model/feature-importance")
def feature_importance(model: LoadedModel = Depends(get_model)):
    return {
        "source": "RandomForest feature_importances_ (mean decrease in impurity) from the fitted artifact. "
        "One-hot columns of each categorical input are summed back into that input.",
        "features": model.global_feature_importance(),
    }


@router.get("/audit-logs")
def audit_logs(
    search: str | None = Query(None, max_length=64),
    activity_type: str | None = None,
    start: date | None = None,
    end: date | None = None,
    status: str | None = Query(None, pattern="^(SUCCESS|FAILURE)$"),
    entity_type: str | None = Query(None, max_length=30),
    tz: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Shared workspace activity feed (actor emails are masked in public mode)."""
    return audit_query(
        db,
        user_id=None,
        only_user=False,
        search=search,
        activity_type=activity_type,
        status=status,
        entity_type=entity_type,
        start=start,
        end=end,
        tz=resolve_tz(tz),
        page=page,
        page_size=page_size,
        mask_actor=True,
    )


@router.get("/settings")
def get_app_settings(request: Request, user: User = Depends(get_workspace_user_dep)):
    settings = get_settings()
    model: LoadedModel | None = getattr(request.app.state, "model", None)
    low, med = user_risk_bands(user)
    return {
        "app": {
            "name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "about": "NextPay - B.Tech CSE machine-learning project: credit card default prediction "
            "and rule-based financial behaviour analytics, served through FastAPI, TiDB (MySQL) and React.",
        },
        "risk_bands": {"low_max": low, "medium_max": med},
        "threshold": {
            "saved": model.threshold if model else None,
            "active": user_threshold(user, model) if model else None,
            "override": (user.settings or {}).get("threshold_override"),
        },
        "workspace": {"name": "NextPay Public Workspace", "shared": True},
    }


@router.put("/settings/risk-bands")
def update_risk_bands(
    body: RiskBands,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ws = get_workspace_user_dep(db)
    ws.settings = {**(ws.settings or {}), "risk_low_max": body.low_max, "risk_medium_max": body.medium_max}
    db.commit()
    log_activity(db, admin.id, "SETTINGS_UPDATED", None, {"risk_low_max": body.low_max, "risk_medium_max": body.medium_max})
    return {
        "low_max": body.low_max,
        "medium_max": body.medium_max,
        "note": "Applies to new predictions. Existing records keep the category assigned at prediction time.",
    }


@router.put("/settings/threshold")
def update_threshold(
    body: ThresholdUpdate,
    admin: User = Depends(require_admin),
    model: LoadedModel = Depends(get_model),
    db: Session = Depends(get_db),
):
    ws = get_workspace_user_dep(db)
    previous = user_threshold(ws, model)
    ws.settings = {**(ws.settings or {}), "threshold_override": body.threshold}
    db.commit()
    log_activity(
        db,
        admin.id,
        "THRESHOLD_CHANGED",
        None,
        {
            "previous": previous,
            "new": body.threshold if body.threshold is not None else model.threshold,
            "restored_saved": body.threshold is None,
        },
    )
    return {"active": user_threshold(ws, model), "saved": model.threshold}
