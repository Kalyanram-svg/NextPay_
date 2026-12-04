"""PostgreSQL rate-limiting, proxy IP handling, Vercel config, and cleanup safety tests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

from app.config import get_settings
from app.database import SessionLocal, build_engine_kwargs
from app.models import RateLimit, User
from app.services import demo_cleanup_service, rate_limit_service
from app.services.workspace_service import PUBLIC_WORKSPACE_EMAIL, get_workspace_user
from tests.conftest import SAMPLE, validate_test_database_url


def _request(host="198.51.100.24", headers=None):
    raw_headers = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({
        "type": "http", "method": "GET", "path": "/", "headers": raw_headers,
        "client": (host, 1234), "server": ("test", 80), "scheme": "http", "query_string": b"",
    })


def test_configured_default_limits_and_vercel_upload_cap():
    settings = get_settings()
    assert settings.BULK_MAX_FILE_MB == 4.0
    assert settings.PUBLIC_REGISTRATION_ENABLED is False
    assert settings.DEMO_MODE_ENABLED is False
    assert settings.PREDICTION_PER_IP_PER_MINUTE == 60
    assert (settings.BULK_PER_IP_PER_MINUTE, settings.BULK_PER_IP_PER_HOUR) == (10, 40)
    assert (settings.RATE_LIMIT_READ_PER_MINUTE, settings.RATE_LIMIT_WRITE_PER_MINUTE, settings.RATE_LIMIT_AUTH_PER_MINUTE) == (300, 60, 10)


def test_auth_registration_and_demo_session_stay_disabled(client):
    assert client.post("/api/auth/register", json={"email": "new@example.com", "password": "Password123"}).status_code == 404
    assert client.post("/api/auth/demo-session").status_code == 404


def test_prediction_route_enforces_postgres_ip_rate_limit(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "PREDICTION_PER_IP_PER_MINUTE", 1)
    payload = {**SAMPLE, "customer_reference": "pg-rl-predict"}
    assert client.post("/api/predict", json=payload).status_code == 201
    rejected = client.post("/api/predict", json=payload)
    assert rejected.status_code == 429
    assert int(rejected.headers["retry-after"]) > 0
    with SessionLocal() as db:
        count = db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key.like("prediction:ip:%:60")))
        assert count == 2


def test_bulk_prediction_route_enforces_postgres_ip_rate_limit(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "BULK_PER_IP_PER_MINUTE", 1)
    csv_body = "customer_reference," + ",".join(SAMPLE.keys()) + "\n" + "bulk-rl," + ",".join(map(str, SAMPLE.values())) + "\n"
    files = {"file": ("sample.csv", csv_body, "text/csv")}
    assert client.post("/api/predict/bulk", files=files).status_code == 201
    rejected = client.post("/api/predict/bulk", files=files)
    assert rejected.status_code == 429
    assert int(rejected.headers["retry-after"]) > 0
    with SessionLocal() as db:
        assert db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key.like("bulk:ip:%:60"))) == 2
        assert db.scalar(select(RateLimit.request_count).where(RateLimit.bucket_key.like("bulk:ip:%:3600"))) == 2


def test_postgres_upsert_counter_is_atomic_across_workers(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    eng_kwargs = build_engine_kwargs(settings.DATABASE_URL, settings)
    eng_kwargs["pool_size"] = 8
    eng_kwargs["max_overflow"] = 0
    worker_engine = create_engine(settings.DATABASE_URL, **eng_kwargs)
    worker_sessions = sessionmaker(bind=worker_engine, expire_on_commit=False)
    monkeypatch.setattr(rate_limit_service, "SessionLocal", worker_sessions)
    request = _request()
    limits = [("ip", "atomic", 60, 100)]
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: rate_limit_service.enforce_rate_limits(request, limits), range(20)))
        with worker_sessions() as db:
            row = db.scalar(select(RateLimit).where(RateLimit.bucket_key.like("atomic:ip:%:60")))
            assert row.request_count == 20
    finally:
        worker_engine.dispose()


def test_database_failure_fails_closed(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)

    class BrokenSessionFactory:
        @staticmethod
        def begin():
            raise OSError("database unavailable")

    monkeypatch.setattr(rate_limit_service, "SessionLocal", BrokenSessionFactory)
    with pytest.raises(HTTPException) as exc:
        rate_limit_service.enforce_rate_limits(_request(), [("ip", "x", 60, 10)])
    assert exc.value.status_code == 503


def test_proxy_header_handling_and_vercel_ip(monkeypatch):
    settings = get_settings()
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", False)
    assert rate_limit_service.client_ip(_request("203.0.113.10", {"x-forwarded-for": "192.0.2.77"})) == "203.0.113.10"

    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    assert rate_limit_service.client_ip(_request("203.0.113.10", {"x-forwarded-for": "192.0.2.77, 10.0.0.1"})) == "192.0.2.77"

    monkeypatch.setenv("VERCEL", "1")
    req = _request("203.0.113.10", {"x-vercel-forwarded-for": "198.51.100.24", "x-forwarded-for": "192.0.2.77"})
    assert rate_limit_service.client_ip(req) == "198.51.100.24"
    assert rate_limit_service.client_ip(_request("203.0.113.10")) == "unknown"


def test_ipv6_prefix_and_hmac_pseudonyms(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    first = rate_limit_service.client_ip(_request("2001:db8:abcd:12::1"))
    second = rate_limit_service.client_ip(_request("2001:db8:abcd:12:ffff::9"))
    assert first == second == "2001:db8:abcd:12::/64"

    ip = "198.51.100.77"
    rate_limit_service.enforce_rate_limits(_request(ip), [("ip", "privacy", 60, 100)])
    expected = hmac.new(settings.RATE_LIMIT_HASH_SECRET.encode(), ip.encode(), hashlib.sha256).hexdigest()
    with SessionLocal() as db:
        bucket = db.scalar(select(RateLimit.bucket_key).where(RateLimit.bucket_key.like("privacy:%")))
    assert expected in bucket
    assert ip not in bucket


def test_cleanup_never_deletes_shared_workspace_and_prunes_expired_rate_limits():
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        ws = get_workspace_user(db)
        ws_id = ws.id
    with SessionLocal.begin() as db:
        ws_row = db.get(User, ws_id)
        ws_row.is_demo = True
        ws_row.last_activity_at = now - timedelta(days=90)
        db.add(User(
            email="admin-keep@example.com",
            password_hash="unused",
            role="ADMIN",
            is_demo=True,
            last_activity_at=now - timedelta(days=90),
        ))
        db.add(RateLimit(
            bucket_key="expired:ip:abc:60",
            window_start=now - timedelta(days=5),
            request_count=12,
            expires_at=now - timedelta(days=2),
        ))
        db.add(RateLimit(
            bucket_key="active:ip:abc:60",
            window_start=now,
            request_count=1,
            expires_at=now + timedelta(days=1),
        ))

    result = demo_cleanup_service.cleanup_demo_workspaces(retention_days=30, batch_size=20, max_batches=2, now=now)
    assert result["users_deleted"] == 0
    assert result["rate_limits_pruned"] == 1
    with SessionLocal() as db:
        assert db.scalar(select(User).where(User.email == PUBLIC_WORKSPACE_EMAIL)) is not None
        assert db.scalar(select(User).where(User.email == "admin-keep@example.com")) is not None
        assert db.scalar(select(RateLimit).where(RateLimit.bucket_key == "expired:ip:abc:60")) is None
        assert db.scalar(select(RateLimit).where(RateLimit.bucket_key == "active:ip:abc:60")) is not None


def test_cron_endpoint_auth_and_missing_secret(client, monkeypatch):
    from app.routes import internal

    settings = get_settings()
    monkeypatch.setattr(settings, "CRON_SECRET", "a-strong-test-cron-secret-123456")
    monkeypatch.setattr(internal, "cleanup_demo_workspaces", lambda **kwargs: {"users_deleted": 0, "rate_limits_pruned": 3, "dry_run": False})
    assert client.get("/api/internal/cron/demo-cleanup").status_code == 401
    assert client.get("/api/internal/cron/demo-cleanup", headers={"Authorization": "Bearer wrong"}).status_code == 401
    success = client.get("/api/internal/cron/demo-cleanup", headers={"Authorization": "Bearer a-strong-test-cron-secret-123456"})
    assert success.status_code == 200 and success.json()["cleanup"]["rate_limits_pruned"] == 3
    monkeypatch.setattr(settings, "CRON_SECRET", "")
    assert client.get("/api/internal/cron/demo-cleanup").status_code == 503


@pytest.mark.parametrize("url", [
    "postgresql+psycopg://user:pass@ep-example.us-east-2.aws.neon.tech/creditshield_test",
    "mysql+pymysql://user:pass@gateway01.ap-southeast-1.prod.aws.tidbcloud.com:4000/creditshield_test",
    "postgresql+psycopg://user:pass@localhost:5432/creditshield",
    "mysql+pymysql://user:pass@localhost:3306/creditshield",
    "postgresql+psycopg://user:pass@remote.example/creditshield_test",
    "postgresql+psycopg://user:pass@localhost:5432/other_test",
])
def test_database_guard_rejects_neon_and_non_test_database(url):
    with pytest.raises(RuntimeError):
        validate_test_database_url(url)


def test_vercel_packaging_and_artifact_configuration():
    backend_dir = Path(__file__).resolve().parent.parent
    vercel_cfg = json.loads((backend_dir / "vercel.json").read_text())
    fn = vercel_cfg["functions"]["app/main.py"]
    assert fn["includeFiles"] == "artifacts/**"
    assert "alembic/**" in fn["excludeFiles"]
    assert "tests/**" in fn["excludeFiles"]
    assert vercel_cfg["crons"][0]["path"] == "/api/internal/cron/demo-cleanup"
    assert (backend_dir / ".python-version").read_text().strip() == "3.13"
    assert (backend_dir / "artifacts" / "credit_default_best_model_final.pkl").exists()
