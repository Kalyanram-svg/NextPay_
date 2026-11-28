"""ML artifact and inference tests - always against the real saved artifact."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import sklearn

from app.config import get_settings
from app.ml.feature_engineering import RAW_FEATURES, build_model_input
from app.ml.model_loader import load_model, sha256_of
from app.services.prediction_service import predict_rows, risk_category
from tests.conftest import GOOD, SAMPLE

BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def model():
    s = get_settings()
    return load_model(s.resolve(s.MODEL_PATH))


def original_checksums():
    lines = (BACKEND / "original_ml_files" / "ORIGINAL_SHA256.txt").read_text().splitlines()
    return {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in lines if line.strip()}


def test_artifact_loads_with_expected_structure(model):
    assert type(model.pipeline.named_steps["clf"]).__name__ == "RandomForestClassifier"
    assert [s for s, _ in model.pipeline.steps] == ["prep", "smote", "encode", "clf"]
    assert model.metadata["classes"] == [0, 1] and model.default_class_index == 1


def test_threshold_loaded_from_artifact(model):
    assert model.threshold == 0.5


def test_dependency_versions_match_artifact(model):
    assert model.metadata["sklearn_version_saved"] == "1.8.0"
    assert sklearn.__version__ == "1.8.0"


def test_artifact_is_the_unchanged_original(model):
    assert model.checksum == original_checksums()["credit_default_best_model_final.pkl"]


def test_original_source_files_unchanged():
    sums = original_checksums()
    folder = BACKEND / "original_ml_files"
    for name in ("Credit_Card_Default_Prediction_Final.ipynb", "credit_default_preprocessing.py"):
        assert sha256_of(folder / name) == sums[name]
    assert sha256_of(BACKEND / "app/ml/credit_default_preprocessing.py") == sums["credit_default_preprocessing.py"]
    s = get_settings()
    assert sha256_of(s.resolve(s.DATASET_PATH)) == sums["default of credit card clients.xls"]


def test_single_unseen_customer_matches_direct_pipeline_call(model):
    result = predict_rows(model, [SAMPLE])[0]
    direct = model.pipeline.predict_proba(build_model_input(pd.DataFrame([SAMPLE]), model.feature_names))[0, 1]
    assert result["probability"] == pytest.approx(direct, abs=1e-12)
    assert result["probability"] == pytest.approx(0.83479, abs=1e-4)  # value from the verification gate


def test_multiple_customers_and_probability_range(model):
    rows = [SAMPLE, GOOD, {**GOOD, "LIMIT_BAL": 500000}]
    probs = [r["probability"] for r in predict_rows(model, rows, with_explanations=False)]
    assert len(probs) == 3 and all(0 <= p <= 1 and np.isfinite(p) for p in probs)
    assert probs[0] > probs[1]


def test_shap_explanation_is_additive(model):
    r = predict_rows(model, [SAMPLE])[0]
    X = build_model_input(pd.DataFrame([SAMPLE]), model.feature_names)
    full = model.explain(X)[0]
    assert full["base_value"] + sum(c["value"] for c in full["contributions"]) == pytest.approx(r["probability"], abs=1e-6)
    assert len(r["explanation"]["contributions"]) == 8


def test_unknown_category_handled_by_fitted_encoder(model):
    # PAY_5 = 1 never occurs in training data (encoder categories lack it): OrdinalEncoder maps it to -1,
    # OneHotEncoder(handle_unknown='ignore') yields all-zeros. Prediction must still be valid.
    cats = model.pipeline.named_steps["prep"].named_transformers_["cat"].named_steps["encoder"].categories_
    assert 1 not in cats[model.cat_cols.index("PAY_5")]
    p = predict_rows(model, [{**GOOD, "PAY_5": 1}], with_explanations=False)[0]["probability"]
    assert 0 <= p <= 1


def test_wrong_feature_order_rejected(model):
    X = build_model_input(pd.DataFrame([SAMPLE]), model.feature_names)
    with pytest.raises(ValueError):
        model.predict_proba_default(X[X.columns[::-1]])


def test_missing_artifact_gives_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="not found"):
        load_model(tmp_path / "missing.pkl")


def test_risk_bands_do_not_affect_class():
    assert risk_category(0.29, 0.3, 0.6) == "Low"
    assert risk_category(0.30, 0.3, 0.6) == "Medium"
    assert risk_category(0.60, 0.3, 0.6) == "High"


def test_metrics_json_matches_artifact(model):
    import json
    s = get_settings()
    m = json.loads(s.resolve(s.METRICS_PATH).read_text())
    assert m["metrics"] == model.metadata["test_metrics"]
    cm = m["confusion_matrix"]
    assert sum(cm.values()) == 6000
    assert (cm["tp"] + cm["tn"]) / 6000 == pytest.approx(m["metrics"]["accuracy"], abs=1e-12)
