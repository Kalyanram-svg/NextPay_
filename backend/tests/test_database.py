from sqlalchemy import inspect

from app.database import engine


def test_tables_indexes_and_foreign_keys():
    insp = inspect(engine)
    assert {"users", "model_versions", "predictions", "bulk_uploads", "audit_logs"} <= set(insp.get_table_names())
    fks = {fk["referred_table"] for fk in insp.get_foreign_keys("predictions")}
    assert {"users", "model_versions", "bulk_uploads"} <= fks
    idx = {i["name"] for i in insp.get_indexes("predictions")}
    assert {"ix_predictions_user_created", "ix_predictions_user_risk"} <= idx
    cols = {c["name"]: str(c["type"]).upper() for c in insp.get_columns("predictions")}
    assert cols["original_input_data"] in ("JSON", "JSONB")
