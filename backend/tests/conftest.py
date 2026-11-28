"""Test configuration: uses a separate PostgreSQL database (creditshield_test)."""
import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://creditshield:creditshield@localhost:5432/creditshield_test")
os.environ["JWT_SECRET_KEY"] = "test-secret-key-not-for-production-use-0123456789"
os.environ["DEMO_MODE_ENABLED"] = "true"
os.environ["DEMO_MODE_ALLOW_TEST_CLIENTS"] = "true"
# Trusted checksum taken from the independently recorded original (not computed from the artifact).
_SUMS = open(os.path.join(os.path.dirname(__file__), "..", "original_ml_files", "ORIGINAL_SHA256.txt")).read()
os.environ["EXPECTED_MODEL_SHA256"] = next(l.split()[0] for l in _SUMS.splitlines() if "credit_default_best_model_final.pkl" in l)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

SAMPLE = dict(LIMIT_BAL=80000, SEX=2, EDUCATION=2, MARRIAGE=1, AGE=31, PAY_0=2, PAY_2=2, PAY_3=0, PAY_4=0,
              PAY_5=0, PAY_6=-1, BILL_AMT1=76500, BILL_AMT2=74100, BILL_AMT3=70250, BILL_AMT4=52000,
              BILL_AMT5=48900, BILL_AMT6=10200, PAY_AMT1=0, PAY_AMT2=3000, PAY_AMT3=2500, PAY_AMT4=2000,
              PAY_AMT5=1800, PAY_AMT6=1500)
GOOD = {**SAMPLE, "PAY_0": -1, "PAY_2": -1, "PAY_6": 0, "BILL_AMT1": 12000, "PAY_AMT1": 12000}


@pytest.fixture(scope="session", autouse=True)
def schema():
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
        c.execute(text("TRUNCATE predictions, bulk_uploads, audit_logs, users RESTART IDENTITY CASCADE"))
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
