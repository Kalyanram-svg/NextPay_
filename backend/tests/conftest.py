"""Test configuration: fail-safe connection to a dedicated local *_test database."""
import os
import hmac
import sys
from urllib.parse import unquote, urlsplit


# A plugin or parent conftest must not have constructed the application engine before
# this test-only database override is installed.
if any(name == "app" or name.startswith("app.") for name in sys.modules):
    raise RuntimeError("The app was imported before test database configuration; start pytest in a fresh process.")


def validate_test_database_url(database_url: str) -> None:
    parsed = urlsplit(database_url)
    hostname = (parsed.hostname or "").lower()
    database_name = unquote(parsed.path.rsplit("/", 1)[-1])
    if hostname == "neon.tech" or hostname.endswith(".neon.tech"):
        raise RuntimeError("Automated tests refuse to connect to a Neon database.")
    if not database_name.endswith("_test"):
        raise RuntimeError("Automated tests require a database name ending in _test.")
    if database_name != "creditshield_test" or hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Automated tests are restricted to the local creditshield_test database.")


_TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if not _TEST_DATABASE_URL or not _TEST_DATABASE_URL.strip():
    raise RuntimeError("TEST_DATABASE_URL must be explicitly set for tests; no default or fallback is allowed.")
validate_test_database_url(_TEST_DATABASE_URL)
os.environ["DATABASE_URL"] = _TEST_DATABASE_URL
os.environ.pop("VERCEL", None)

# Parse and validate the test URL without displaying it, then clear any cached Settings
# object before importing the module that creates the process-global SQLAlchemy engine.
from sqlalchemy.engine import URL, make_url  # noqa: E402

_EXPECTED_ENGINE_URL = make_url(_TEST_DATABASE_URL)


def _safe_target(url: URL) -> str:
    return (f"host={url.host!r}, username={url.username!r}, database={url.database!r}, "
            f"password_present={bool(url.password)}")


def _validate_engine_url(actual: URL, expected: URL) -> None:
    target_ok = (
        actual.username == "creditshield"
        and actual.host in {"localhost", "127.0.0.1", "::1"}
        and actual.database == "creditshield_test"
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
        raise RuntimeError(
            "Unsafe or mismatched pytest SQLAlchemy engine URL; refusing schema operations ("
            f"{_safe_target(actual)})."
        )


from app.config import get_settings  # noqa: E402

get_settings.cache_clear()

os.environ["JWT_SECRET_KEY"] = "test-secret-key-not-for-production-use-0123456789"
os.environ["RATE_LIMIT_HASH_SECRET"] = "test-rate-limit-hmac-secret-0123456789-abcdef"
os.environ["RATE_LIMIT_ENABLED"] = "true"
for _name, _value in {
    "DEMO_SESSION_PER_IP_PER_MINUTE": "20",
    "DEMO_SESSION_PER_IP_PER_HOUR": "100",
    "PREDICTION_PER_USER_PER_MINUTE": "30",
    "PREDICTION_PER_IP_PER_MINUTE": "60",
    "BULK_PER_USER_PER_MINUTE": "5",
    "BULK_PER_USER_PER_HOUR": "20",
    "BULK_PER_IP_PER_MINUTE": "10",
    "BULK_PER_IP_PER_HOUR": "40",
}.items():
    os.environ[_name] = _value
os.environ["DEMO_MODE_ENABLED"] = "true"
os.environ["DEMO_MODE_ALLOW_TEST_CLIENTS"] = "false"
# Trusted checksum taken from the independently recorded original (not computed from the artifact).
_SUMS = open(os.path.join(os.path.dirname(__file__), "..", "original_ml_files", "ORIGINAL_SHA256.txt")).read()
os.environ["EXPECTED_MODEL_SHA256"] = next(l.split()[0] for l in _SUMS.splitlines() if "credit_default_best_model_final.pkl" in l)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import Base, engine  # noqa: E402
_validate_engine_url(engine.url, _EXPECTED_ENGINE_URL)
from app.main import app  # noqa: E402

SAMPLE = dict(LIMIT_BAL=80000, SEX=2, EDUCATION=2, MARRIAGE=1, AGE=31, PAY_0=2, PAY_2=2, PAY_3=0, PAY_4=0,
              PAY_5=0, PAY_6=-1, BILL_AMT1=76500, BILL_AMT2=74100, BILL_AMT3=70250, BILL_AMT4=52000,
              BILL_AMT5=48900, BILL_AMT6=10200, PAY_AMT1=0, PAY_AMT2=3000, PAY_AMT3=2500, PAY_AMT4=2000,
              PAY_AMT5=1800, PAY_AMT6=1500)
GOOD = {**SAMPLE, "PAY_0": -1, "PAY_2": -1, "PAY_6": 0, "BILL_AMT1": 12000, "PAY_AMT1": 12000}


@pytest.fixture(scope="session", autouse=True)
def schema():
    # Recheck the actual global engine immediately before destructive fixture setup.
    _validate_engine_url(engine.url, _EXPECTED_ENGINE_URL)
    Base.metadata.drop_all(engine)
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)"))
        c.execute(text("INSERT INTO alembic_version VALUES ('test')"))
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    with engine.begin() as c:
        c.execute(text("TRUNCATE rate_limits, predictions, bulk_uploads, audit_logs, users RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # runs lifespan -> loads the real artifact once
        yield c


def register_and_login(client, email="alice@example.com", password="Password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def auth(client):
    return register_and_login(client)
