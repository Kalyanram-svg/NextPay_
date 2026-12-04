"""Enhancement 7 - consolidated, independent health checks."""
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.database import SessionLocal, get_db
from app.models import AuditLog, Prediction
from app.services import health_service
from tests.helpers import make_prediction
from tests.test_integrity import restore, settings  # noqa: F401  (fixtures)
from tests.test_rbac import admin  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def fresh_cache():
    health_service._cache.clear()
    yield
    health_service._cache.clear()


def counts():
    with SessionLocal() as db:
        return db.scalar(select(func.count(Prediction.id))), db.scalar(select(func.count(AuditLog.id)))


def test_all_components_healthy_and_public_response_leaks_nothing(client):
    r = client.get("/api/health").json()
    c = r["components"]
    assert r["status"] == "ok" and r["model_loaded"] and r["database_connected"]
    assert [c[k]["status"] for k in ("backend_api", "database", "ml_model", "model_artifact", "artifact_integrity", "prediction_service")] == \
        ["AVAILABLE", "CONNECTED", "LOADED", "AVAILABLE", "VERIFIED", "OPERATIONAL"]
    text = str(r).lower()
    assert "ef00ea53" not in text and "artifacts/" not in text and "password" not in text and "postgresql+" not in text and "mysql+" not in text
    assert "not implemented" in r["drift_monitoring"].lower()


def test_test_inference_writes_nothing(client):
    before = counts()
    first = client.get("/api/health").json()["components"]["prediction_service"]
    health_service._cache.clear()
    second = client.get("/api/health").json()["components"]["prediction_service"]
    assert counts() == before
    assert 0 <= first["test_probability"] <= 1 and first["test_probability"] == second["test_probability"]  # deterministic model


def test_database_down_is_reported_independently(client):
    from app.database import engine
    if engine.dialect.name == "mysql":
        broken = sessionmaker(bind=create_engine("mysql+pymysql://nobody:x@127.0.0.1:1/none", connect_args={"connect_timeout": 1}, pool_pre_ping=False))
    else:
        broken = sessionmaker(bind=create_engine("postgresql+psycopg://nobody:x@127.0.0.1:1/none?connect_timeout=1", pool_pre_ping=False))

    def broken_db():
        db = broken()
        try:
            yield db
        finally:
            db.close()

    client.app.dependency_overrides[get_db] = broken_db
    try:
        r = client.get("/api/health").json()
    finally:
        client.app.dependency_overrides.clear()
    c = r["components"]
    assert r["status"] == "degraded" and r["database_connected"] is False
    assert c["database"]["status"] == "DISCONNECTED" and c["backend_api"]["status"] == "AVAILABLE"
    assert c["ml_model"]["status"] == "LOADED" and c["artifact_integrity"]["status"] == "VERIFIED"
    assert c["prediction_service"]["status"] == "OPERATIONAL"  # inference does not need the database


def test_model_not_loaded_but_artifact_fine(client):
    saved = client.app.state.model
    client.app.state.model = None
    try:
        c = client.get("/api/health").json()["components"]
    finally:
        client.app.state.model = saved
    assert c["ml_model"]["status"] == "NOT_LOADED" and c["prediction_service"]["status"] == "ERROR"
    assert c["model_artifact"]["status"] == "AVAILABLE" and c["artifact_integrity"]["status"] == "VERIFIED"
    assert c["database"]["status"] == "CONNECTED"


def test_inference_error_is_reported(client, monkeypatch):
    import app.services.prediction_service as ps
    monkeypatch.setattr(ps, "predict_rows", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    c = client.get("/api/health").json()["components"]
    assert c["prediction_service"]["status"] == "ERROR" and "boom" not in str(c)
    assert c["ml_model"]["status"] == "LOADED"


def test_integrity_failure_shown(client, settings, restore):  # noqa: F811
    settings.EXPECTED_MODEL_SHA256 = "0" * 64
    r = client.get("/api/health").json()
    assert r["components"]["artifact_integrity"]["status"] == "FAILED"
    assert r["components"]["artifact_integrity"]["detail"] == "MISMATCH" and r["status"] == "degraded"


def test_system_health_details_public(client, auth):  # noqa: F811
    make_prediction(client, auth, "H-1")
    u = client.get("/api/system/health").json()
    assert u["active_model_version"] == "Random Forest + SMOTENC v1.0.0"
    assert u["thresholds"] == {"saved": 0.5, "active_for_you": 0.5}
    assert u["your_predictions"]["total"] == 1 and u["your_predictions"]["last_prediction_at"]
    assert u["last_model_verification"] and u["last_verification_status"] == "VERIFIED"
