import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

class CreditDefaultFeatureEngineer(BaseEstimator, TransformerMixin):
    """Applies the feature engineering used by the credit-default notebook."""
    def fit(self, X, y=None):
        return self

    def transform(self, X):
        X = X.copy()
        if "ID" in X.columns:
            X = X.drop(columns=["ID"])
        X["EDUCATION"] = X["EDUCATION"].replace({0: 4, 5: 4, 6: 4})
        X["MARRIAGE"] = X["MARRIAGE"].replace({0: 3})

        bill_cols = [f"BILL_AMT{i}" for i in range(1, 7)]
        pay_amt_cols = [f"PAY_AMT{i}" for i in range(1, 7)]
        pay_status_cols = ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]

        X["AVG_BILL_AMT"] = X[bill_cols].mean(axis=1)
        X["MAX_BILL_AMT"] = X[bill_cols].max(axis=1)
        X["TOTAL_PAY_AMT"] = X[pay_amt_cols].sum(axis=1)
        X["NUM_DELAYED_MONTHS"] = (X[pay_status_cols] > 0).sum(axis=1)
        X["MAX_REPAY_DELAY"] = X[pay_status_cols].max(axis=1)
        X["CREDIT_UTIL_RATIO"] = X["BILL_AMT1"] / X["LIMIT_BAL"].replace(0, np.nan)
        X["PAY_TO_BILL_RATIO"] = X["PAY_AMT1"] / X["BILL_AMT1"].replace(0, np.nan)
        X["NONPOSITIVE_BILL"] = (X["BILL_AMT1"] <= 0).astype(int)
        X["BILL_CHANGE"] = X["BILL_AMT1"] - X["BILL_AMT2"]
        X["AVG_CREDIT_UTIL_RATIO"] = X[bill_cols].mean(axis=1) / X["LIMIT_BAL"].replace(0, np.nan)
        X["TOTAL_DELAY_SEVERITY"] = X[pay_status_cols].clip(lower=0).sum(axis=1)
        X["PAYMENT_CHANGE"] = X["PAY_AMT1"] - X["PAY_AMT2"]
        return X
