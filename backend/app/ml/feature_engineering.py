"""Feature engineering for the API.

This module does NOT re-implement the formulas. It reuses the user's original
`credit_default_preprocessing.CreditDefaultFeatureEngineer` (copied unchanged
into this package), which was verified to produce output identical to the
notebook's Step 5 (cleaning) and Step 6 (feature engineering) on all 30,000
dataset rows.
"""
import numpy as np
import pandas as pd

from app.ml.credit_default_preprocessing import CreditDefaultFeatureEngineer

# The 23 original customer inputs, in dataset order.
DEMOGRAPHIC = ["LIMIT_BAL", "SEX", "EDUCATION", "MARRIAGE", "AGE"]
PAY_STATUS = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]
BILL_AMTS = [f"BILL_AMT{i}" for i in range(1, 7)]
PAY_AMTS = [f"PAY_AMT{i}" for i in range(1, 7)]
RAW_FEATURES = DEMOGRAPHIC + PAY_STATUS + BILL_AMTS + PAY_AMTS

ENGINEERED_FEATURES = [
    "AVG_BILL_AMT", "MAX_BILL_AMT", "TOTAL_PAY_AMT", "NUM_DELAYED_MONTHS",
    "MAX_REPAY_DELAY", "CREDIT_UTIL_RATIO", "PAY_TO_BILL_RATIO", "NONPOSITIVE_BILL",
    "BILL_CHANGE", "AVG_CREDIT_UTIL_RATIO", "TOTAL_DELAY_SEVERITY", "PAYMENT_CHANGE",
]

# Allowed values, taken from the dataset's encoding conventions.
ALLOWED_VALUES = {
    "SEX": {1, 2},
    "EDUCATION": {0, 1, 2, 3, 4, 5, 6},  # 0/5/6 are merged into 4 by the original cleaning
    "MARRIAGE": {0, 1, 2, 3},            # 0 is merged into 3 by the original cleaning
    **{c: set(range(-2, 9)) for c in PAY_STATUS},  # -2..8 as observed in the dataset
}
NUMERIC_RANGES = {
    "LIMIT_BAL": (1, 10_000_000),
    "AGE": (18, 100),
    **{c: (-10_000_000, 10_000_000) for c in BILL_AMTS},  # negative bills = credit balance
    **{c: (0, 10_000_000) for c in PAY_AMTS},
}

_engineer = CreditDefaultFeatureEngineer()


def build_model_input(raw: pd.DataFrame, feature_names: list[str]) -> pd.DataFrame:
    """Apply the original cleaning + feature engineering and order columns exactly
    as recorded in the artifact's `feature_names`."""
    missing = [c for c in RAW_FEATURES if c not in raw.columns]
    if missing:
        raise ValueError(f"Missing input columns: {missing}")
    engineered = _engineer.transform(raw[RAW_FEATURES].astype("int64"))
    return engineered[feature_names]


def engineered_dict(X: pd.DataFrame, i: int) -> dict:
    """JSON-safe dict of row i's engineered features, keeping each column's dtype (NaN -> None)."""
    out = {}
    for name in ENGINEERED_FEATURES:
        value = X[name].iloc[i]
        if value is None or (isinstance(value, float) and np.isnan(value)):
            out[name] = None
        else:
            out[name] = float(value) if isinstance(value, (float, np.floating)) else int(value)
    return out
