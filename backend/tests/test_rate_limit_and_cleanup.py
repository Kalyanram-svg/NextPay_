from datetime import datetime, timedelta, timezone
import hashlib
import hmac

import pytest
from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

from app.config import get_settings
from app.database import SessionLocal
from app.models import (
    AnomalyReview,
    AuditLog,
    BulkUpload,
    CustomerDataDispute,
    Prediction,
    PredictionOutcome,
    RateLimit,
    User,
    WatchlistEntry,
)
from app.services import demo_cleanup_service, rate_limit_service
from tests.conftest import GOOD, SAMPLE, validate_test_database_url


def _request(host="198.51.100.24", headers=None):
    raw_headers = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({
        "type": "http", "method": "GET", "path": "/", "headers": raw_headers,
        "client": (host, 1234), "server": ("test", 80), "scheme": "http", "query_string": b"",
    })


def _demo(client):
    response = client.post("/api/auth/demo-session")
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_configured_default_rate_limits_are_exact():
    settings = get_settings()
    assert (settings.DEMO_SESSION_PER_IP_PER_MINUTE, settings.DEMO_SESSION_PER_IP_PER_HOUR) == (20, 100)
    assert (settings.PREDICTION_PER_USER_PER_MINUTE, settings.PREDICTION_PER_IP_PER_MINUTE) == (30, 60)
    assert (settings.BULK_PER_USER_PER_MINUTE, settings.BULK_PER_USER_PER_HOUR) == (5, 20)
    assert (settings.BULK_PER_IP_PER_MINUTE, settings.BULK_PER_IP_PER_HOUR) == (10, 40)


def test_visitors_are_isolated_and_cannot_access_admin_routes(client):
    first, second = _demo(client), _demo(client)
    a = client.post("/api/predict", headers=first, json={**SAMPLE, "customer_reference": "visitor-a"})
    b = client.post("/api/predict", headers=second, json={**GOOD, "customer_reference": "visitor-b"})
    assert a.status_code == b.status_code == 201
    assert client.get("/api/predictions", headers=first).json()["items"][0]["customer_reference"] == "visitor-a"
    assert client.get("/api/predictions", headers=second).json()["items"][0]["customer_reference"] == "visitor-b"
    assert client.get("/api/admin/overview", headers=first).status_code == 403


def test_prediction_rate_limit_returns_retry_after_and_persists_rejected_counter(client, auth, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "PREDICTION_PER_USER_PER_MINUTE", 1)
    payload = {**SAMPLE, "customer_reference": "limited"}
    assert client.post("/api/predict", headers=auth, json=payload).status_code == 201
    rejected = client.post("/api/predict", headers=auth, json=payload)
    assert rejected.status_code == 429
    assert int(rejected.headers["retry-after"]) > 0
    with SessionLocal() as db:
        count = db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key.like("prediction:user:%")))
        assert count == 2


def test_bulk_prediction_rate_limit_is_attached_to_real_route(client, auth, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "BULK_PER_USER_PER_MINUTE", 1)
    csv_body = "customer_reference," + ",".join(SAMPLE.keys()) + "\n" + "bulk-limited," + ",".join(map(str, SAMPLE.values())) + "\n"
    files = {"file": ("sample.csv", csv_body, "text/csv")}
    assert client.post("/api/predict/bulk", headers=auth, files=files).status_code == 201
    rejected = client.post("/api/predict/bulk", headers=auth, files=files)
    assert rejected.status_code == 429
    assert "retry-after" in rejected.headers


def test_postgres_upsert_counter_is_atomic_across_workers(monkeypatch):
    worker_engine = create_engine(get_settings().DATABASE_URL, pool_size=8, max_overflow=0, pool_pre_ping=True)
    worker_sessions = sessionmaker(bind=worker_engine, expire_on_commit=False)
    monkeypatch.setattr(rate_limit_service, "SessionLocal", worker_sessions)
    request = _request()
    limits = [("user", "atomic:test", 60, 100)]
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: rate_limit_service.enforce_rate_limits(request, limits), range(20)))
        with worker_sessions() as db:
            row = db.scalar(select(RateLimit).where(RateLimit.bucket_key == "atomic:test:user:60"))
            assert row.request_count == 20
    finally:
        worker_engine.dispose()


def test_database_failure_fails_closed(monkeypatch):
    class BrokenSessionFactory:
        @staticmethod
        def begin():
            raise OSError("database unavailable")

    monkeypatch.setattr(rate_limit_service, "SessionLocal", BrokenSessionFactory)
    with pytest.raises(HTTPException) as exc:
        rate_limit_service.enforce_rate_limits(_request(), [("user", "x", 60, 10)])
    assert exc.value.status_code == 503


def test_forwarded_header_spoofing_is_ignored_outside_vercel(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(get_settings(), "TRUST_PROXY_HEADERS", False)
    request = _request("203.0.113.10", {"x-forwarded-for": "192.0.2.77"})
    assert rate_limit_service.client_ip(request) == "203.0.113.10"


def test_vercel_client_ip_uses_only_vercel_header(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    request = _request("203.0.113.10", {
        "x-vercel-forwarded-for": "198.51.100.24", "x-forwarded-for": "192.0.2.77",
    })
    assert rate_limit_service.client_ip(request) == "198.51.100.24"
    assert rate_limit_service.client_ip(_request("203.0.113.10")) == "unknown"


def test_ipv6_is_normalized_to_64_bit_prefix():
    first = rate_limit_service.client_ip(_request("2001:db8:abcd:12::1"))
    second = rate_limit_service.client_ip(_request("2001:db8:abcd:12:ffff::9"))
    assert first == second == "2001:db8:abcd:12::/64"


def test_ip_buckets_are_hmac_pseudonyms_and_store_no_raw_ip():
    ip = "198.51.100.77"
    request = _request(ip)
    rate_limit_service.enforce_rate_limits(request, [("ip", "privacy", 60, 100)])
    expected = hmac.new(get_settings().RATE_LIMIT_HASH_SECRET.encode(), ip.encode(), hashlib.sha256).hexdigest()
    with SessionLocal() as db:
        bucket = db.scalar(select(RateLimit.bucket_key).where(RateLimit.bucket_key.like("privacy:%")))
    assert expected in bucket
    assert ip not in bucket


def test_demo_activity_refreshes_read_only_requests_only_after_15_minutes(client):
    headers = _demo(client)
    user_id = client.get("/api/auth/me", headers=headers).json()["id"]
    old = datetime.now(timezone.utc) - timedelta(minutes=20)
    with SessionLocal.begin() as db:
        db.execute(update(User).where(User.id == user_id).values(last_activity_at=old))
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    with SessionLocal() as db:
        after_refresh = db.get(User, user_id).last_activity_at
    assert after_refresh > old + timedelta(minutes=15)
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    with SessionLocal() as db:
        assert db.get(User, user_id).last_activity_at == after_refresh


def test_cleanup_preserves_active_registered_and_admin_accounts(client):
    active_headers = _demo(client)
    active_id = client.get("/api/auth/me", headers=active_headers).json()["id"]
    client.post("/api/auth/register", json={"email": "keep@example.com", "password": "Password123"})
    with SessionLocal.begin() as db:
        db.execute(update(User).where(User.email == "keep@example.com").values(last_activity_at=datetime.now(timezone.utc) - timedelta(days=90)))
        db.add(User(email="admin-keep@example.com", password_hash="unused", role="ADMIN", is_demo=True,
                    last_activity_at=datetime.now(timezone.utc) - timedelta(days=90)))
    result = demo_cleanup_service.cleanup_demo_workspaces(retention_days=30, batch_size=20, max_batches=2)
    assert result["users_deleted"] == 0
    with SessionLocal() as db:
        assert db.get(User, active_id) is not None
        assert db.scalar(select(User).where(User.email == "keep@example.com")) is not None
        assert db.scalar(select(User).where(User.email == "admin-keep@example.com")) is not None


def test_cleanup_dry_run_reports_without_deleting(client):
    headers = _demo(client)
    user_id = client.get("/api/auth/me", headers=headers).json()["id"]
    with SessionLocal.begin() as db:
        db.execute(update(User).where(User.id == user_id).values(last_activity_at=datetime.now(timezone.utc) - timedelta(days=60)))
    result = demo_cleanup_service.cleanup_demo_workspaces(dry_run=True, batch_size=10, max_batches=1)
    assert result["eligible_users"] == 1 and result["users_deleted"] == 0
    with SessionLocal() as db:
        assert db.get(User, user_id) is not None


def test_cleanup_deletes_owned_records_in_foreign_key_safe_order(client):
    headers = _demo(client)
    user_id = client.get("/api/auth/me", headers=headers).json()["id"]
    prediction = client.post("/api/predict", headers=headers, json={**SAMPLE, "customer_reference": "cleanup-customer"})
    assert prediction.status_code == 201
    prediction_id = prediction.json()["id"]
    with SessionLocal.begin() as db:
        db.add_all([
            PredictionOutcome(prediction_id=prediction_id, outcome="PAID", updated_by=user_id),
            AnomalyReview(user_id=user_id, prediction_id=prediction_id, anomaly_key="test"),
            WatchlistEntry(user_id=user_id, customer_reference="cleanup-customer"),
            CustomerDataDispute(
                user_id=user_id, prediction_id=prediction_id, customer_reference="cleanup-customer",
                disputed_field="BILL_AMT1", original_value=1, reported_value=2,
                dispute_category="Other Financial Data Discrepancy", description="cleanup test",
            ),
            BulkUpload(user_id=user_id, file_name="cleanup.csv", total_records=0, valid_records=0,
                       invalid_records=0, default_count=0, non_default_count=0,
                       processing_status="complete", error_rows=[]),
            AuditLog(user_id=user_id, activity_type="SIMULATION_RUN", entity_type="prediction",
                     status="SUCCESS", meta={}),
        ])
        db.execute(update(User).where(User.id == user_id).values(last_activity_at=datetime.now(timezone.utc) - timedelta(days=60)))
    result = demo_cleanup_service.cleanup_demo_workspaces(retention_days=30, batch_size=10, max_batches=1)
    assert result["users_deleted"] == 1
    assert result["records_deleted"]["prediction_outcomes"] == 1
    assert result["records_deleted"]["anomaly_reviews"] == 1
    assert result["records_deleted"]["customer_data_disputes"] == 1
    with SessionLocal() as db:
        assert db.get(User, user_id) is None
        assert db.get(Prediction, prediction_id) is None
        assert db.scalar(select(WatchlistEntry).where(WatchlistEntry.user_id == user_id)) is None


def test_cleanup_skips_user_rows_locked_by_another_worker(client, monkeypatch):
    headers = _demo(client)
    user_id = client.get("/api/auth/me", headers=headers).json()["id"]
    with SessionLocal.begin() as db:
        db.execute(update(User).where(User.id == user_id).values(last_activity_at=datetime.now(timezone.utc) - timedelta(days=60)))
    # A separate engine with two pooled connections lets the cleanup worker contend with the lock.
    worker_engine = create_engine(get_settings().DATABASE_URL, pool_size=2, max_overflow=0, pool_pre_ping=True)
    worker_sessions = sessionmaker(bind=worker_engine, expire_on_commit=False)
    monkeypatch.setattr(demo_cleanup_service, "SessionLocal", worker_sessions)
    try:
        with worker_sessions.begin() as locker:
            locker.execute(select(User.id).where(User.id == user_id).with_for_update())
            result = demo_cleanup_service.cleanup_demo_workspaces(batch_size=10, max_batches=1)
            assert result["users_deleted"] == 0
        with SessionLocal() as db:
            assert db.get(User, user_id) is not None
    finally:
        worker_engine.dispose()


def test_cron_endpoint_auth_and_missing_secret(client, monkeypatch):
    from app.routes import internal

    settings = get_settings()
    monkeypatch.setattr(settings, "CRON_SECRET", "a-strong-test-cron-secret-123456")
    monkeypatch.setattr(internal, "cleanup_demo_workspaces", lambda **kwargs: {"users_deleted": 0, "dry_run": False})
    assert client.get("/api/internal/cron/demo-cleanup").status_code == 401
    assert client.get("/api/internal/cron/demo-cleanup", headers={"Authorization": "Bearer wrong"}).status_code == 401
    success = client.get("/api/internal/cron/demo-cleanup", headers={"Authorization": "Bearer a-strong-test-cron-secret-123456"})
    assert success.status_code == 200 and success.json()["cleanup"]["users_deleted"] == 0
    monkeypatch.setattr(settings, "CRON_SECRET", "")
    assert client.get("/api/internal/cron/demo-cleanup").status_code == 503


@pytest.mark.parametrize("url", [
    "postgresql+psycopg://user:pass@ep-example.us-east-2.aws.neon.tech/creditshield_test",
    "postgresql+psycopg://user:pass@localhost:5432/creditshield",
    "postgresql+psycopg://user:pass@remote.example/creditshield_test",
    "postgresql+psycopg://user:pass@localhost:5432/other_test",
])
def test_database_guard_rejects_neon_and_non_test_database(url):
    with pytest.raises(RuntimeError):
        validate_test_database_url(url)


def test_demo_and_bulk_limits_include_required_windows():
    settings = get_settings()
    assert settings.DEMO_SESSION_PER_IP_PER_MINUTE == 20
    assert settings.DEMO_SESSION_PER_IP_PER_HOUR == 100
    assert (settings.BULK_PER_USER_PER_MINUTE, settings.BULK_PER_USER_PER_HOUR) == (5, 20)
    assert (settings.BULK_PER_IP_PER_MINUTE, settings.BULK_PER_IP_PER_HOUR) == (10, 40)


def test_demo_session_ip_limit_is_enforced_and_persisted(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "DEMO_SESSION_PER_IP_PER_MINUTE", 1)
    assert client.post("/api/auth/demo-session").status_code == 200
    rejected = client.post("/api/auth/demo-session")
    assert rejected.status_code == 429
    assert int(rejected.headers["retry-after"]) > 0
    with SessionLocal() as db:
        count = db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key.like("demo:ip:%:60")))
        assert count == 2


def test_bulk_user_and_ip_minute_hour_buckets_are_all_incremented_and_enforced():
    request = _request("198.51.100.88")
    limits = [
        ("user", "bulk:user:902", 60, 1),
        ("user", "bulk:user:902", 3600, 1),
        ("ip", "bulk", 60, 1),
        ("ip", "bulk", 3600, 1),
    ]
    rate_limit_service.enforce_rate_limits(request, limits)
    with pytest.raises(HTTPException) as exc:
        rate_limit_service.enforce_rate_limits(request, limits)
    assert exc.value.status_code == 429
    assert int(exc.value.headers["Retry-After"]) > 0
    with SessionLocal() as db:
        assert db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key == "bulk:user:902:user:60")) == 2
        assert db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key == "bulk:user:902:user:3600")) == 2
        assert db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key.like("bulk:ip:%:60"))) == 2
        assert db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key.like("bulk:ip:%:3600"))) == 2
