"""Shared helpers for the enhancement tests (test database only)."""
from datetime import datetime, timezone

from sqlalchemy import text

from app.database import engine
from tests.conftest import GOOD, SAMPLE


def make_prediction(client, auth, ref, high=True, at: datetime | None = None) -> dict:
    body = client.post("/api/predict", headers=auth, json={**(SAMPLE if high else GOOD), "customer_reference": ref}).json()
    if at is not None:
        set_created_at(body["id"], at)
    return body


def set_created_at(prediction_id: int, at: datetime):
    val = at.astimezone(timezone.utc).replace(tzinfo=None) if engine.dialect.name == "mysql" and at.tzinfo else at
    with engine.begin() as c:
        c.execute(text("UPDATE predictions SET created_at = :t WHERE id = :i"), {"t": val, "i": prediction_id})
