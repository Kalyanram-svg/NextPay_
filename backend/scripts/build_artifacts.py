"""Builds artifacts/model_metrics.json and artifacts/dataset_summary.json.

Run from the backend folder:  python scripts/build_artifacts.py

* model_metrics.json  - copies the hold-out metrics saved INSIDE the artifact
  (`test_metrics`) and derives the confusion matrix from them. No model is
  trained or re-evaluated here.
* dataset_summary.json - descriptive statistics of the original UCI dataset
  for the "Historical dataset analytics" page.
"""
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
from app.config import get_settings  # noqa: E402

settings = get_settings()
TARGET = "default payment next month"

# Hold-out test split in the notebook: test_size=0.20, stratified, random_state=42.
TEST_ROWS = 6000


def build_metrics() -> dict:
    bundle = joblib.load(settings.resolve(settings.MODEL_PATH))
    m = bundle["test_metrics"]
    df = pd.read_excel(settings.resolve(settings.DATASET_PATH), header=1)
    # Stratified split preserves the class ratio; 6636/30000 positives -> 1327 in a 6000-row test set.
    positives = int(round(TEST_ROWS * (df[TARGET] == 1).mean()))
    negatives = TEST_ROWS - positives
    tp = int(round(m["recall"] * positives))
    fn = positives - tp
    fp = int(round(tp / m["precision"] - tp))
    tn = negatives - fp
    # Verify the derived matrix reproduces every saved metric.
    check = {
        "accuracy": (tp + tn) / TEST_ROWS,
        "precision": tp / (tp + fp),
        "recall": tp / (tp + fn),
        "specificity": tn / (tn + fp),
    }
    for key, value in check.items():
        assert abs(value - m[key]) < 1e-9, (key, value, m[key])

    return {
        "source": "Saved inside the model artifact (`test_metrics`). Measured on the notebook's 20% "
                  "stratified hold-out set (random_state=42) BEFORE the final pipeline was refit on all "
                  "30,000 rows (see artifact `training_note`).",
        "metrics": {k: float(v) for k, v in m.items()},
        "threshold": float(bundle["selected_threshold"]),
        "test_rows": TEST_ROWS,
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "confusion_matrix_source": "Derived arithmetically from the saved accuracy/precision/recall/specificity "
                                   "and the hold-out class counts; it reproduces all four saved metrics exactly.",
        "unavailable": {
            "roc_curve": "The artifact stores only summary metrics, not hold-out probabilities, and the final "
                         "model was refit on every dataset row - no untouched data remains to plot curves.",
            "pr_curve": "Same reason as the ROC curve.",
            "brier_score": "Requires hold-out probabilities, which were not saved.",
            "calibration": "Requires hold-out probabilities, which were not saved.",
        },
        "training_note": bundle.get("training_note"),
    }


def build_dataset_summary() -> dict:
    df = pd.read_excel(settings.resolve(settings.DATASET_PATH), header=1)
    y = df[TARGET]

    def rate_by(series: pd.Series) -> list[dict]:
        g = pd.DataFrame({"k": series, "y": y}).groupby("k", observed=True)["y"]
        return [{"group": str(k), "count": int(c), "default_rate": float(r)}
                for k, c, r in zip(g.count().index, g.count().values, g.mean().values)]

    age_bins = pd.cut(df["AGE"], [20, 25, 30, 35, 40, 45, 50, 60, 80],
                      labels=["21-25", "26-30", "31-35", "36-40", "41-45", "46-50", "51-60", "61+"])
    lim_bins = pd.cut(df["LIMIT_BAL"], [0, 50_000, 100_000, 200_000, 300_000, 500_000, 1_000_001],
                      labels=["<=50K", "50-100K", "100-200K", "200-300K", "300-500K", ">500K"])
    corr_cols = ["LIMIT_BAL", "AGE", "PAY_0", "PAY_2", "PAY_3", "BILL_AMT1", "PAY_AMT1", "PAY_AMT2", TARGET]
    corr = df[corr_cols].corr().round(3)
    months = ["Sep", "Aug", "Jul", "Jun", "May", "Apr"]
    return {
        "source": "Original UCI 'default of credit card clients' dataset (30,000 rows). Historical data - "
                  "not predictions made in this application.",
        "rows": int(len(df)),
        "default_distribution": {"no_default": int((y == 0).sum()), "default": int((y == 1).sum())},
        "age_groups": rate_by(age_bins),
        "limit_groups": rate_by(lim_bins),
        "pay0_status": rate_by(df["PAY_0"]),
        "bill_payment_by_month": [
            {"month": months[i],
             "avg_bill_default": float(df.loc[y == 1, f"BILL_AMT{i+1}"].mean()),
             "avg_bill_no_default": float(df.loc[y == 0, f"BILL_AMT{i+1}"].mean()),
             "avg_pay_default": float(df.loc[y == 1, f"PAY_AMT{i+1}"].mean()),
             "avg_pay_no_default": float(df.loc[y == 0, f"PAY_AMT{i+1}"].mean())}
            for i in range(6)
        ][::-1],
        "correlation": {"columns": [c if c != TARGET else "DEFAULT" for c in corr_cols],
                        "matrix": corr.values.tolist()},
        "limit_bal_stats": {k: float(v) for k, v in df["LIMIT_BAL"].describe().items()},
    }


if __name__ == "__main__":
    for path, builder in [(settings.METRICS_PATH, build_metrics), (settings.DATASET_SUMMARY_PATH, build_dataset_summary)]:
        out = settings.resolve(path)
        out.write_text(json.dumps(builder(), indent=2, default=lambda o: o.item() if isinstance(o, np.generic) else str(o)))
        print("wrote", out)
