"""Enhancement 4 - SHA-256 artifact verification and model version history.
Tampering tests use COPIES of the artifact in a temp folder; the real file is never modified."""
import os
import shutil
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.ml.model_loader import sha256_of
from app.models import AuditLog, ModelVersion
from app.services import integrity_service as integ
from tests.conftest import SAMPLE
from tests.helpers import make_prediction

TRUSTED = os.environ["EXPECTED_MODEL_SHA256"]


@pytest.fixture
def settings():
    return get_settings()


@pytest.fixture
def artifact_copy(tmp_path, settings):
    dst = tmp_path / "credit_default_best_model_final.pkl"
    shutil.copy(settings.resolve(settings.MODEL_PATH), dst)
    return dst


@pytest.fixture
def restore(client, settings):
    """Re-initialise the real app with the real configuration after each test."""
    original = (settings.MODEL_PATH, settings.EXPECTED_MODEL_SHA256)
    yield
    settings.MODEL_PATH, settings.EXPECTED_MODEL_SHA256 = original
    integ.initialize_model(client.app, SessionLocal)
    assert client.app.state.model is not None


def test_real_artifact_matches_trusted_checksum(settings):
    r = integ.verify_artifact(settings.resolve(settings.MODEL_PATH), TRUSTED)
    assert r["status"] == "VERIFIED" and r["actual_checksum"] == TRUSTED


def test_wrong_checksum_and_not_configured_and_missing(artifact_copy, tmp_path):
    assert integ.verify_artifact(artifact_copy, "0" * 64)["status"] == "MISMATCH"
    assert integ.verify_artifact(artifact_copy, "")["status"] == "NOT_CONFIGURED"
    missing = integ.verify_artifact(tmp_path / "nope.pkl", TRUSTED)
    assert missing["status"] == "MISSING_ARTIFACT" and missing["artifact_available"] is False


def test_replaced_artifact_is_never_unpickled(client, auth, artifact_copy, settings, restore, monkeypatch):
    with open(artifact_copy, "ab") as fh:
        fh.write(b"tampered")
    settings.MODEL_PATH = str(artifact_copy)
    called = []
    monkeypatch.setattr(integ, "load_model", lambda *a: called.append(a))
    integ.initialize_model(client.app, SessionLocal)
    assert called == [] and client.app.state.model is None
    assert "does NOT match" in client.app.state.model_error
    # prediction disabled, history and reports still available
    r = client.post("/api/predict", headers=auth, json=SAMPLE)
    assert r.status_code == 503 and "does NOT match" in r.json()["detail"]
    integ_status = client.get("/api/model/integrity", headers=auth).json()
    assert integ_status["status"] == "MISMATCH" and integ_status["model_loaded"] is False
    assert integ_status["actual_checksum"] == sha256_of(artifact_copy) and integ_status["expected_checksum"] == TRUSTED
    assert client.get("/api/predictions", headers=auth).status_code == 200
    assert client.get("/api/model/versions", headers=auth).status_code == 200
    with SessionLocal() as db:
        ev = db.scalars(select(AuditLog).where(AuditLog.activity_type == "MODEL_CHECKSUM_FAILED")).all()[-1]
        assert ev.user_id is None and ev.status == "FAILURE" and ev.meta["status"] == "MISMATCH"
        assert db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == TRUSTED)).last_verification_status == "MISMATCH"
        assert db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == sha256_of(artifact_copy))) is None  # not registered


def test_missing_expected_checksum_fails_closed(client, auth, settings, restore):
    settings.EXPECTED_MODEL_SHA256 = ""
    integ.initialize_model(client.app, SessionLocal)
    assert client.app.state.model is None and "not set" in client.app.state.model_error
    assert client.post("/api/predict", headers=auth, json=SAMPLE).status_code == 503


def test_missing_artifact(client, auth, tmp_path, settings, restore):
    settings.MODEL_PATH = str(tmp_path / "gone.pkl")
    integ.initialize_model(client.app, SessionLocal)
    assert client.app.state.model is None and "not found" in client.app.state.model_error
    assert client.get("/api/health").json()["model_loaded"] is False


def test_verified_load_records_timestamp_and_prediction_unchanged(client, auth, restore):
    integ.initialize_model(client.app, SessionLocal)
    assert client.app.state.model is not None
    assert client.app.state.model.threshold == 0.5 and len(client.app.state.model.feature_names) == 35
    v = client.get("/api/model/versions", headers=auth).json()
    active = next(x for x in v["versions"] if x["active"])
    assert active["artifact_checksum"] == TRUSTED and active["last_verification_status"] == "VERIFIED"
    assert active["last_verified_at"] and active["sklearn_version"] == "1.8.0" and active["threshold"] == 0.5
    assert v["active_version_id"] == active["id"]
    assert make_prediction(client, auth, "AFTER-VERIFY")["default_probability"] == pytest.approx(0.83479, abs=1e-4)


def test_runtime_replacement_disables_prediction(client, auth, artifact_copy, settings, restore):
    settings.MODEL_PATH = str(artifact_copy)
    integ.initialize_model(client.app, SessionLocal)
    assert client.app.state.model is not None
    with open(artifact_copy, "ab") as fh:
        fh.write(b"x")
    r = client.get("/api/model/integrity", headers=auth).json()
    assert r["status"] == "MISMATCH" and r["model_loaded"] is False
    assert client.post("/api/predict", headers=auth, json=SAMPLE).status_code == 503


def test_new_artifact_cannot_reuse_a_version_label(settings):
    fake = SimpleNamespace(checksum="f" * 64, estimator_name="X", artifact_path=settings.resolve(settings.MODEL_PATH),
                           threshold=0.5, metadata={})
    with SessionLocal() as db, pytest.raises(ValueError, match="already registered"):
        integ.register_version(db, fake)
    with SessionLocal() as db:
        assert db.scalar(select(ModelVersion).where(ModelVersion.artifact_checksum == "f" * 64)) is None


def test_version_history_requires_login(client):
    assert client.get("/api/model/versions").status_code == 401
    assert client.get("/api/model/integrity").status_code == 401
