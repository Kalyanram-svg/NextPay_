"""Test configuration: fail-safe connection to the local test database (creditshield_test)."""
import hmac
import os
from urllib.parse import unquote, urlsplit


def validate_test_database_url(database_url: str) -> None:
    parsed = urlsplit(database_url)
    hostname = (parsed.hostname or "").lower()
    database_name = unquote(parsed.path.rsplit("/", 1)[-1])
    if hostname == "neon.tech" or hostname.endswith(".neon.tech"):
        raise RuntimeError("Automated tests refuse to connect to a Neon database.")
    if hostname == "tidbcloud.com" or hostname.endswith(".tidbcloud.com"):
        raise RuntimeError("Automated tests refuse to connect to a TiDB Cloud database.")
    if not database_name.endswith("_test"):
        raise RuntimeError("Automated tests require a database name ending in _test.")
    if database_name != "creditshield_test" or hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Automated tests are restricted to the local creditshield_test database.")


_TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://creditshield:creditshield@localhost:5432/creditshield_test"
)
validate_test_database_url(_TEST_DATABASE_URL)
os.environ["DATABASE_URL"] = _TEST_DATABASE_URL
os.environ.pop("VERCEL", None)

from sqlalchemy.engine import URL, make_url  # noqa: E402

_EXPECTED_ENGINE_URL = make_url(_TEST_DATABASE_URL)


def _validate_engine_url(actual: URL, expected: URL) -> None:
    target_ok = (
        actual.host in {"localhost", "127.0.0.1", "::1"}
        and actual.database == "creditshield_test"
        and bool(actual.username)
        and bool(actual.password)
    )
    passwords_match = bool(actual.password and expected.password) and hmac.compare_digest(
        actual.password.encode("utf-8"), expected.password.encode("utf-8")
    )
    urls_match = (
        actual.drivername == expected.drivername
        and actual.username == expected.username
        and actual.host == expected.host
        and actual.port == expected.port
        and actual.database == expected.database
        and dict(actual.query) == dict(expected.query)
        and passwords_match
    )
    if not target_ok or not urls_match:
        raise RuntimeError("Unsafe or mismatched pytest SQLAlchemy engine URL; refusing schema operations.")


from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

os.environ["JWT_SECRET_KEY"] = "test-secret-key-not-for-production-use-0123456789"
os.environ["RATE_LIMIT_HASH_SECRET"] = "test-rate-limit-hmac-secret-0123456789-abcdef"
os.environ["DEMO_MODE_ENABLED"] = "false"
os.environ["PUBLIC_REGISTRATION_ENABLED"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"
# Trusted checksum taken from the independently recorded original (not computed from the artifact).
_SUMS = open(os.path.join(os.path.dirname(__file__), "..", "original_ml_files", "ORIGINAL_SHA256.txt")).read()
os.environ["EXPECTED_MODEL_SHA256"] = next(l.split()[0] for l in _SUMS.splitlines() if "credit_default_best_model_final.pkl" in l)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402

_validate_engine_url(engine.url, _EXPECTED_ENGINE_URL)
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import create_access_token, hash_password  # noqa: E402

SAMPLE = dict(LIMIT_BAL=80000, SEX=2, EDUCATION=2, MARRIAGE=1, AGE=31, PAY_0=2, PAY_2=2, PAY_3=0, PAY_4=0,
              PAY_5=0, PAY_6=-1, BILL_AMT1=76500, BILL_AMT2=74100, BILL_AMT3=70250, BILL_AMT4=52000,
              BILL_AMT5=48900, BILL_AMT6=10200, PAY_AMT1=0, PAY_AMT2=3000, PAY_AMT3=2500, PAY_AMT4=2000,
              PAY_AMT5=1800, PAY_AMT6=1500)
GOOD = {**SAMPLE, "PAY_0": -1, "PAY_2": -1, "PAY_6": 0, "BILL_AMT1": 12000, "PAY_AMT1": 12000}


_EXTRA_TABLES = (
    "rate_limits",
    "public_workspace_anomaly_archive",
    "public_workspace_watchlist_archive",
    "public_workspace_ownership_backup",
    "playing_with_neon",
    "alembic_version",
)

_TRUNCATE_TABLES = (
    "rate_limits",
    "customer_data_disputes",
    "watchlist_entries",
    "anomaly_reviews",
    "prediction_outcomes",
    "predictions",
    "bulk_uploads",
    "audit_logs",
    "users",
)


@pytest.fixture(scope="session", autouse=True)
def schema():
    _validate_engine_url(engine.url, _EXPECTED_ENGINE_URL)
    if engine.dialect.name == "mysql":
        with engine.begin() as c:
            c.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            try:
                for tbl in _EXTRA_TABLES:
                    c.execute(text(f"DROP TABLE IF EXISTS `{tbl}`"))
                for tbl in Base.metadata.tables:
                    c.execute(text(f"DROP TABLE IF EXISTS `{tbl}`"))
            finally:
                c.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    else:
        with engine.begin() as c:
            c.execute(text(
                "DROP TABLE IF EXISTS rate_limits, public_workspace_anomaly_archive, "
                "public_workspace_watchlist_archive, public_workspace_ownership_backup, "
                "playing_with_neon, alembic_version CASCADE"
            ))
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)"))
        c.execute(text("INSERT INTO alembic_version VALUES ('test')"))
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    if engine.dialect.name == "mysql":
        with engine.begin() as c:
            c.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            try:
                for tbl in _TRUNCATE_TABLES:
                    c.execute(text(f"TRUNCATE TABLE `{tbl}`"))
            finally:
                c.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    else:
        with engine.begin() as c:
            c.execute(text(
                "TRUNCATE rate_limits, customer_data_disputes, watchlist_entries, anomaly_reviews, "
                "prediction_outcomes, predictions, bulk_uploads, audit_logs, users RESTART IDENTITY CASCADE"
            ))
    yield


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # runs lifespan -> loads the real artifact once
        yield c


def register_and_login(client, email="alice@example.com", password="Password123", full_name=None):
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email.lower()))
        if u is None:
            u = User(
                email=email.lower(),
                full_name=full_name,
                password_hash=hash_password(password),
                role="USER",
                is_active=True,
                settings={},
            )
            db.add(u)
            db.commit()
            db.refresh(u)
    r = client.post("/api/auth/login", json={"email": email.lower(), "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth():
    """Public dashboard mode: no Authorization header is needed for normal workflows."""
    return {}
