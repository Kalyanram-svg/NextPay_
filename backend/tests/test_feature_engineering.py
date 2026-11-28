"""Backend feature engineering must equal the notebook's Step 5 + Step 6 code."""
import numpy as np
import pandas as pd
import pytest

from app.config import get_settings
from app.ml.feature_engineering import ENGINEERED_FEATURES, RAW_FEATURES, build_model_input
from app.ml.model_loader import load_model

TARGET = "default payment next month"


def notebook_feature_engineering(df: pd.DataFrame) -> pd.DataFrame:
    """Verbatim logic from notebook cells 'STEP 5: DATA CLEANING' and 'STEP 6: FEATURE ENGINEERING'."""
    d = df.copy()
    d["EDUCATION"] = d["EDUCATION"].replace({0: 4, 5: 4, 6: 4})
    d["MARRIAGE"] = d["MARRIAGE"].replace({0: 3})
    bill = [f"BILL_AMT{i}" for i in range(1, 7)]
    pay = [f"PAY_AMT{i}" for i in range(1, 7)]
    st = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]
    d["AVG_BILL_AMT"] = d[bill].mean(axis=1)
    d["MAX_BILL_AMT"] = d[bill].max(axis=1)
    d["TOTAL_PAY_AMT"] = d[pay].sum(axis=1)
    d["NUM_DELAYED_MONTHS"] = (d[st] > 0).sum(axis=1)
    d["MAX_REPAY_DELAY"] = d[st].max(axis=1)
    d["CREDIT_UTIL_RATIO"] = d["BILL_AMT1"] / d["LIMIT_BAL"].replace(0, np.nan)
    d["PAY_TO_BILL_RATIO"] = d["PAY_AMT1"] / d["BILL_AMT1"].replace(0, np.nan)
    d["NONPOSITIVE_BILL"] = (d["BILL_AMT1"] <= 0).astype(int)
    d["BILL_CHANGE"] = d["BILL_AMT1"] - d["BILL_AMT2"]
    d["AVG_CREDIT_UTIL_RATIO"] = d[bill].mean(axis=1) / d["LIMIT_BAL"].replace(0, np.nan)
    d["TOTAL_DELAY_SEVERITY"] = d[st].clip(lower=0).sum(axis=1)
    d["PAYMENT_CHANGE"] = d["PAY_AMT1"] - d["PAY_AMT2"]
    return d


@pytest.fixture(scope="module")
def dataset():
    s = get_settings()
    return pd.read_excel(s.resolve(s.DATASET_PATH), header=1)


@pytest.fixture(scope="module")
def model():
    s = get_settings()
    return load_model(s.resolve(s.MODEL_PATH))


def test_matches_notebook_on_full_dataset(dataset, model):
    ours = build_model_input(dataset[RAW_FEATURES], model.feature_names)
    expected = notebook_feature_engineering(dataset[RAW_FEATURES])[model.feature_names]
    pd.testing.assert_frame_equal(ours.reset_index(drop=True), expected.reset_index(drop=True))


def test_feature_count_names_and_order(model):
    assert len(RAW_FEATURES) == 23 and len(ENGINEERED_FEATURES) == 12
    assert model.feature_names == RAW_FEATURES + ENGINEERED_FEATURES
    assert len(model.feature_names) == 35


def test_category_cleaning(model):
    row = {c: 0 for c in RAW_FEATURES} | {"LIMIT_BAL": 10000, "AGE": 30, "SEX": 1, "EDUCATION": 6, "MARRIAGE": 0}
    X = build_model_input(pd.DataFrame([row]), model.feature_names)
    assert X.loc[0, "EDUCATION"] == 4 and X.loc[0, "MARRIAGE"] == 3


def test_undefined_ratio_is_nan_not_crash(model):
    row = {c: 0 for c in RAW_FEATURES} | {"LIMIT_BAL": 10000, "AGE": 30, "SEX": 1, "EDUCATION": 1, "MARRIAGE": 1}
    X = build_model_input(pd.DataFrame([row]), model.feature_names)
    assert np.isnan(X.loc[0, "PAY_TO_BILL_RATIO"])  # BILL_AMT1 == 0 -> NaN, imputed by the fitted pipeline
    p = model.predict_proba_default(X)
    assert 0 <= p[0] <= 1


def test_missing_input_column_rejected(model):
    with pytest.raises(ValueError):
        build_model_input(pd.DataFrame([{"LIMIT_BAL": 1}]), model.feature_names)
