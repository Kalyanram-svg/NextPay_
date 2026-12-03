"""Public shared workspace, legacy data visibility, CORS, security headers, and rate limiting."""
from sqlalchemy import delete, func, select

from app.config import get_settings
from app.database import SessionLocal
from app.models import Prediction, RateLimit, User
from app.security import verify_password
from app.services.workspace_service import PUBLIC_WORKSPACE_EMAIL, get_workspace_user
from tests.conftest import GOOD, SAMPLE


def test_workspace_user_is_singleton_and_cannot_log_in(client):
    with SessionLocal() as db:
        u1 = get_workspace_user(db)
        u2 = get_workspace_user(db)
        assert u1.id == u2.id
        assert u1.email == PUBLIC_WORKSPACE_EMAIL
        assert verify_password("anything", u1.password_hash) is False
        assert db.scalar(select(func.count(User.id)).where(User.email == PUBLIC_WORKSPACE_EMAIL)) == 1
    assert client.post("/api/auth/login", json={"email": PUBLIC_WORKSPACE_EMAIL, "password": "anything"}).status_code in (401, 422)


def test_legacy_visitor_records_are_visible_in_public_workspace(client):
    # Simulate an existing visitor user and prediction already in PostgreSQL before migration.
    with SessionLocal() as db:
        visitor = User(
            email="nextpay-demo@local.invalid",
            full_name="Old Visitor",
            password_hash="!locked!",
            role="USER",
            is_active=True,
            settings={},
        )
        db.add(visitor)
        db.commit()
        db.refresh(visitor)

    # First create a prediction to ensure model_version exists, then insert a legacy-owned row.
    r1 = client.post("/api/predict", json={**SAMPLE, "customer_reference": "NEW-WS-1"})
    assert r1.status_code == 201
    mv_id = r1.json()["model_version_id"]

    with SessionLocal() as db:
        legacy_pred = Prediction(
            user_id=visitor.id,
            customer_reference="LEGACY-VISITOR-1",
            original_input_data=GOOD,
            engineered_features=r1.json()["engineered_features"],
            explanation=None,
            default_probability=0.12,
            predicted_class=0,
            risk_category="Low",
            threshold_used=0.5,
            model_version_id=mv_id,
        )
        db.add(legacy_pred)
        db.commit()
        db.refresh(legacy_pred)
        legacy_id = legacy_pred.id

    listing = client.get("/api/predictions").json()
    refs = {i["customer_reference"] for i in listing["items"]}
    assert {"NEW-WS-1", "LEGACY-VISITOR-1"} <= refs
    assert client.get(f"/api/predictions/{legacy_id}").status_code == 200
    assert client.get("/api/analytics/summary").json()["total"] == 2
    assert client.post("/api/watchlist", json={"customer_reference": "LEGACY-VISITOR-1"}).status_code == 201


def test_cors_and_security_headers(client):
    origin = "https://nextpay-frontend.seelamkalyanram1622.workers.dev"
    preflight = client.options(
        "/api/predict",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == origin

    resp = client.get("/api/health", headers={"Origin": origin})
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == origin
    assert "content-disposition" in (resp.headers.get("access-control-expose-headers") or "").lower()
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    bad = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert bad.headers.get("access-control-allow-origin") is None


def test_rate_limiting_returns_429_when_exceeded(client, monkeypatch):
    settings = get_settings()
    with SessionLocal.begin() as db:
        db.execute(delete(RateLimit))
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_READ_PER_MINUTE", 3)
    try:
        for _ in range(3):
            assert client.get("/api/health").status_code == 200
        limited = client.get("/api/health")
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) > 0
        assert "Rate limit exceeded" in limited.json()["detail"]
        with SessionLocal() as db:
            count = db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key.like("read:ip:%:60")))
            assert count == 4
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(RateLimit))
