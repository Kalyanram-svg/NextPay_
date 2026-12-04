"""Consolidated health checks. Each component is checked on its own, so one failure never
makes another component look healthy (or unhealthy).

The prediction-service check runs a controlled inference on a FIXED, SYNTHETIC customer. It does
not touch the database: nothing is stored, no analytics change, the model and threshold are unchanged.
Model drift is NOT monitored by this application.
"""
import logging
import time

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings

logger = logging.getLogger("creditshield.health")

# Invented values in the dataset's coding; not a real customer and not a dataset row.
SYNTHETIC_HEALTH_SAMPLE = dict(
    LIMIT_BAL=50000, SEX=1, EDUCATION=2, MARRIAGE=2, AGE=35, PAY_0=0, PAY_2=0, PAY_3=0, PAY_4=0, PAY_5=0, PAY_6=0,
    BILL_AMT1=20000, BILL_AMT2=19000, BILL_AMT3=18000, BILL_AMT4=17000, BILL_AMT5=16000, BILL_AMT6=15000,
    PAY_AMT1=2000, PAY_AMT2=2000, PAY_AMT3=2000, PAY_AMT4=2000, PAY_AMT5=2000, PAY_AMT6=2000)
_INFERENCE_CACHE_SECONDS = 30
_cache: dict = {}


def check_database(db: Session) -> dict:
    dialect = getattr(getattr(db, "bind", None), "dialect", None)
    label = "TiDB (MySQL)" if dialect and dialect.name == "mysql" else "PostgreSQL"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db.rollback()
        return {"status": "DISCONNECTED", "message": f"Cannot connect to {label}.", "migration_revision": None}
    try:
        rev = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        db.rollback()
        rev = None
    return {"status": "CONNECTED", "message": f"{label} is reachable.", "migration_revision": rev}


def check_prediction_service(model) -> dict:
    if model is None:
        return {"status": "ERROR", "message": "No verified model is loaded, so predictions cannot run."}
    key = id(model)
    cached = _cache.get(key)
    if cached and time.monotonic() - cached[0] < _INFERENCE_CACHE_SECONDS:
        return cached[1]
    from app.services.prediction_service import predict_rows  # same path as real predictions, minus the DB write
    started = time.perf_counter()
    try:
        prob = predict_rows(model, [SYNTHETIC_HEALTH_SAMPLE], with_explanations=False)[0]["probability"]
        ok = bool(np.isfinite(prob)) and 0.0 <= prob <= 1.0
        result = {"status": "OPERATIONAL" if ok else "ERROR",
                  "message": "Test inference on a fixed synthetic customer succeeded." if ok else "Test inference returned an invalid probability.",
                  "test_probability": round(float(prob), 6), "latency_ms": round((time.perf_counter() - started) * 1000, 1)}
    except Exception:
        logger.exception("Health test inference failed")
        result = {"status": "ERROR", "message": "Test inference raised an error (see server log)."}
    _cache.clear()
    _cache[key] = (time.monotonic(), result)
    return result


def components(app, db: Session) -> dict:
    """Public component statuses: no counts, file paths, checksums or secrets."""
    from app.services import integrity_service
    settings = get_settings()
    database = check_database(db)
    try:
        integrity = integrity_service.recheck(app, db) if database["status"] == "CONNECTED" else \
            integrity_service.verify_artifact(settings.resolve(settings.MODEL_PATH), settings.EXPECTED_MODEL_SHA256)
    except Exception:
        logger.exception("Integrity re-check failed")
        db.rollback()
        integrity = integrity_service.verify_artifact(settings.resolve(settings.MODEL_PATH), settings.EXPECTED_MODEL_SHA256)
    model = getattr(app.state, "model", None)
    return {
        "backend_api": {"status": "AVAILABLE", "message": "The API answered this request."},
        "database": {k: v for k, v in database.items() if k != "migration_revision"},
        "ml_model": {"status": "LOADED" if model else "NOT_LOADED",
                     "message": "The verified model is loaded in memory." if model else "Prediction is disabled (HTTP 503)."},
        "model_artifact": {"status": "AVAILABLE" if integrity["artifact_available"] else "MISSING",
                           "message": "Model file found." if integrity["artifact_available"] else "Model file not found."},
        "artifact_integrity": {"status": "VERIFIED" if integrity["verified"] else "FAILED",
                               "detail": integrity["status"], "message": integrity["message"]},
        "prediction_service": check_prediction_service(model),
    }
