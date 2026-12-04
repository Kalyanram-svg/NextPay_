"""Prediction-consistency regression check (read-only)."""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import text

from app.database import SessionLocal, engine
from tests.helpers import make_prediction

spec = importlib.util.spec_from_file_location("vpc", Path(__file__).resolve().parent.parent / "scripts" / "verify_prediction_consistency.py")
vpc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vpc)


def test_stored_predictions_are_reproduced_exactly(client, auth):
    for i in range(3):
        make_prediction(client, auth, f"C-{i}", high=i % 2 == 0)
    with SessionLocal() as db:
        r = vpc.check(db, client.app.state.model)
    assert r["checked"] == 3 and r["issues"] == [] and r["max_abs_difference"] <= vpc.TOLERANCE


def test_discrepancy_is_reported_not_corrected(client, auth):
    p = make_prediction(client, auth, "TAMPERED")
    with engine.begin() as c:
        c.execute(text("UPDATE predictions SET default_probability = 0.1 WHERE id = :i"), {"i": p["id"]})
    with vpc.readonly_session(engine) as db:
        r = vpc.check(db, client.app.state.model)
        with pytest.raises(Exception, match="read-only|READ ONLY|write statements are blocked"):
            db.execute(text("UPDATE predictions SET default_probability = 0.5"))
    assert [i["reference"] for i in r["issues"]] == ["TAMPERED"]
    assert any("probability stored 0.1" in x for x in r["issues"][0]["problems"])
    with SessionLocal() as db:
        assert db.execute(text("SELECT default_probability FROM predictions WHERE id=:i"), {"i": p["id"]}).scalar() == 0.1
    assert [i["reference"] for i in r["issues"]] == ["TAMPERED"]
    assert any("probability stored 0.1" in x for x in r["issues"][0]["problems"])
    with SessionLocal() as db:
        assert db.execute(text("SELECT default_probability FROM predictions WHERE id=:i"), {"i": p["id"]}).scalar() == 0.1
