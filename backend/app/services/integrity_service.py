"""Model artifact integrity verification (SHA-256).

The trusted checksum comes from EXPECTED_MODEL_SHA256 in the environment, set independently of the
artifact. The artifact is hashed and compared BEFORE it is unpickled, because unpickling an
unexpected file could execute code. If verification fails the model is not loaded, prediction
endpoints return 503, and stored history/reports stay available.

This module never modifies, retrains or replaces the model; it only reads the file.
"""
import hmac
import logging
from datetime import datetime, timezone

from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.ml.model_loader import load_model, sha256_of
from app.models import ModelVersion
from app.services.audit_service import log_activity

logger = logging.getLogger("creditshield.integrity")

VERIFIED, MISMATCH, MISSING, NOT_CONFIGURED = "VERIFIED", "MISMATCH", "MISSING_ARTIFACT", "NOT_CONFIGURED"
MESSAGES = {
    VERIFIED: "Artifact checksum matches EXPECTED_MODEL_SHA256.",
    MISMATCH: "Artifact checksum does NOT match EXPECTED_MODEL_SHA256. The model was not loaded.",
    MISSING: "Model artifact file not found. The model was not loaded.",
    NOT_CONFIGURED: "EXPECTED_MODEL_SHA256 is not set, so the artifact cannot be verified. The model was not loaded.",
}


def verify_artifact(path, expected: str | None) -> dict:
    """Pure check: reads the file, never unpickles it."""
    expected = (expected or "").strip().lower()
    result = {"artifact_filename": path.name, "artifact_available": path.exists(), "expected_checksum": expected or None,
              "actual_checksum": None, "verified_at": datetime.now(timezone.utc)}
    if not result["artifact_available"]:
        status = MISSING
    else:
        result["actual_checksum"] = sha256_of(path)
        if not expected:
            status = NOT_CONFIGURED
        else:
            status = VERIFIED if hmac.compare_digest(result["actual_checksum"], expected) else MISMATCH
    return {**result, "status": status, "verified": status == VERIFIED, "message": MESSAGES[status]}


def _record(db: Session, result: dict, mv: ModelVersion | None):
    if mv is not None:  # only verification columns change; the version's own metadata is never overwritten
        mv.last_verified_at = result["verified_at"]
        mv.last_verification_status = result["status"]
        db.commit()
    meta = {"status": result["status"], "artifact": result["artifact_filename"],
            "expected": (result["expected_checksum"] or "")[:16] or None,
            "actual": (result["actual_checksum"] or "")[:16] or None}
    if result["verified"]:
        log_activity(db, None, "MODEL_INTEGRITY_VERIFIED", mv.id if mv else None, meta)
    else:
        log_activity(db, None, "MODEL_CHECKSUM_FAILED", mv.id if mv else None, meta, status="FAILURE")


def register_version(db: Session, model) -> ModelVersion:
    """Registers a verified artifact as a model version (or returns the existing row).
    A different artifact may not reuse an existing version label - history must stay unambiguous."""
    from app.services.prediction_service import get_or_create_model_version
    settings = get_settings()
    existing = db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == model.checksum))
    if existing is None:
        clash = db.scalar(select(ModelVersion).where(ModelVersion.model_version == settings.MODEL_VERSION))
        if clash is not None:
            raise ValueError(f"MODEL_VERSION {settings.MODEL_VERSION} is already registered for a different artifact "
                             f"({clash.artifact_checksum[:12]}...). Set a new MODEL_VERSION for the new artifact.")
    mv = get_or_create_model_version(db, model)
    if mv.sklearn_version is None:
        mv.sklearn_version = model.metadata.get("sklearn_version_saved")
        db.commit()
    return mv


def initialize_model(app: FastAPI, db_factory) -> None:
    """Startup: verify -> load -> register -> record. Sets app.state.model/model_error/integrity."""
    settings = get_settings()
    path = settings.resolve(settings.MODEL_PATH)
    app.state.model, app.state.model_error = None, None
    result = verify_artifact(path, settings.EXPECTED_MODEL_SHA256)
    app.state.integrity = result
    mv = None
    if result["verified"]:
        try:
            model = load_model(path)
            if model.checksum != result["actual_checksum"]:  # file changed between hashing and loading
                raise RuntimeError("Artifact changed while loading.")
            with db_factory() as db:
                mv = register_version(db, model)
                _record(db, result, mv)
            app.state.model = model
            logger.info("Model verified (%s) and loaded: %s v%s", result["actual_checksum"][:12], mv.model_name, mv.model_version)
            return
        except Exception as exc:
            app.state.model_error = str(exc)
            logger.error("MODEL FAILED TO LOAD - prediction disabled: %s", exc)
            return
    app.state.model_error = result["message"]
    logger.error("MODEL INTEGRITY CHECK FAILED - prediction disabled: %s", result["message"])
    try:
        with db_factory() as db:
            if result["expected_checksum"]:
                mv = db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == result["expected_checksum"]))
            _record(db, result, mv)
    except Exception:
        logger.exception("Could not record the failed verification (is the database migrated?)")


def recheck(app: FastAPI, db: Session) -> dict:
    """Re-hashes the artifact on disk (no unpickling). If it no longer matches while a model is
    loaded, prediction is disabled until the application is restarted with the trusted artifact."""
    settings = get_settings()
    result = verify_artifact(settings.resolve(settings.MODEL_PATH), settings.EXPECTED_MODEL_SHA256)
    previous = getattr(app.state, "integrity", None) or {}
    if getattr(app.state, "model", None) is not None and not result["verified"]:
        app.state.model = None
        app.state.model_error = "Artifact on disk changed after startup: " + result["message"]
        mv = db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == result["expected_checksum"])) \
            if result["expected_checksum"] else None
        _record(db, result, mv)
    elif result["verified"] and previous.get("status") == VERIFIED:
        result["verified_at"] = previous["verified_at"]  # unchanged since the recorded verification
    if not (getattr(app.state, "model", None) is None and result["verified"]):
        app.state.integrity = result
    return result
