"""Loads the user's saved model artifact exactly once at startup.

Nothing here retrains, modifies or re-saves the artifact.
"""
import hashlib
import logging
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.exceptions import InconsistentVersionWarning

logger = logging.getLogger("creditshield.model")

REQUIRED_KEYS = {"pipeline", "selected_threshold", "feature_names", "num_cols", "cat_cols"}
DEFAULT_CLASS = 1  # dataset target: 1 = "default payment next month"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class LoadedModel:
    pipeline: object
    threshold: float
    feature_names: list[str]
    num_cols: list[str]
    cat_cols: list[str]
    default_class_index: int
    estimator_name: str
    artifact_path: Path
    checksum: str
    metadata: dict = field(default_factory=dict)
    _explainer: object = None

    # ---------- prediction ----------
    def predict_proba_default(self, X: pd.DataFrame) -> np.ndarray:
        if list(X.columns) != self.feature_names:
            raise ValueError("Input columns do not match the artifact's feature order.")
        probs = self.pipeline.predict_proba(X)[:, self.default_class_index]
        if not np.all(np.isfinite(probs)) or probs.min() < 0 or probs.max() > 1:
            raise RuntimeError("Model returned an invalid probability.")
        return probs

    # ---------- interpretation ----------
    def transformed_feature_groups(self) -> list[str]:
        """Maps each of the classifier's internal columns back to its original feature.

        prep outputs num_cols then cat_cols; `encode` passes numerics through and
        one-hot encodes the categoricals, so one-hot columns are grouped back
        under their source categorical feature.
        """
        names = self.pipeline.named_steps["encode"].get_feature_names_out()
        source = self.num_cols + self.cat_cols
        groups = []
        for name in names:
            idx = int(name[1:].split("_")[0])  # 'x27_3.0' -> 27
            groups.append(source[idx])
        return groups

    def global_feature_importance(self) -> list[dict]:
        clf = self.pipeline.named_steps["clf"]
        imp = pd.Series(clf.feature_importances_, index=self.transformed_feature_groups())
        agg = imp.groupby(level=0).sum().sort_values(ascending=False)
        return [{"feature": k, "importance": float(v)} for k, v in agg.items()]

    def explain(self, X: pd.DataFrame) -> list[dict]:
        """Per-prediction TreeSHAP contributions toward the default class,
        aggregated from internal one-hot columns back to the 35 model inputs.
        Returns one dict per row: base_value, contributions (sorted by |value|)."""
        import shap  # imported lazily: optional dependency

        steps = self.pipeline.named_steps
        Z = steps["encode"].transform(steps["prep"].transform(X))
        if self._explainer is None:
            self._explainer = shap.TreeExplainer(steps["clf"])
        values = np.asarray(self._explainer.shap_values(Z))  # (rows, features, classes)
        base = float(np.ravel(self._explainer.expected_value)[self.default_class_index])
        groups = self.transformed_feature_groups()
        results = []
        for r in range(values.shape[0]):
            contrib = pd.Series(values[r, :, self.default_class_index], index=groups)
            contrib = contrib.groupby(level=0).sum()
            ordered = contrib.reindex(contrib.abs().sort_values(ascending=False).index)
            results.append({
                "base_value": base,
                "contributions": [{"feature": k, "value": float(v)} for k, v in ordered.items()],
            })
        return results


def load_model(path: Path) -> LoadedModel:
    if not path.exists():
        raise FileNotFoundError(f"Model artifact not found at '{path}'.")
    # scikit-learn emits InconsistentVersionWarning when the artifact was pickled with a
    # different version; no warning means saved version == runtime version.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", InconsistentVersionWarning)
        bundle = joblib.load(path)
    mismatches = [w.message for w in caught if isinstance(w.message, InconsistentVersionWarning)]
    saved_version = mismatches[0].original_sklearn_version if mismatches else sklearn.__version__
    if not isinstance(bundle, dict) or not REQUIRED_KEYS.issubset(bundle):
        raise ValueError(f"Artifact is missing required keys: {REQUIRED_KEYS - set(bundle or {})}")

    pipeline = bundle["pipeline"]
    if not hasattr(pipeline, "predict_proba"):
        raise TypeError("Saved pipeline does not provide predict_proba().")
    classes = list(pipeline.classes_)
    if DEFAULT_CLASS not in classes:
        raise ValueError(f"Default class {DEFAULT_CLASS} not in model classes {classes}.")

    clf = pipeline.named_steps["clf"]
    metadata = {
        "best_model_name": bundle.get("best_model_name"),
        "estimator_class": type(clf).__name__,
        "estimator_params": {
            k: v for k, v in clf.get_params().items()
            if k in ("n_estimators", "min_samples_leaf", "max_depth", "max_features", "random_state")
        },
        "resampling": bundle.get("resampling"),
        "training_rows": bundle.get("training_rows"),
        "training_note": bundle.get("training_note"),
        "test_metrics": bundle.get("test_metrics"),
        "pipeline_steps": [name for name, _ in pipeline.steps],
        "sklearn_version_saved": saved_version,
        "sklearn_version_runtime": sklearn.__version__,
        "classes": [int(c) for c in classes],
    }
    if mismatches:
        metadata["compatibility_warning"] = str(mismatches[0])
        logger.warning("Artifact saved with scikit-learn %s, running %s.", saved_version, sklearn.__version__)

    return LoadedModel(
        pipeline=pipeline,
        threshold=float(bundle["selected_threshold"]),
        feature_names=list(bundle["feature_names"]),
        num_cols=list(bundle["num_cols"]),
        cat_cols=list(bundle["cat_cols"]),
        default_class_index=classes.index(DEFAULT_CLASS),
        estimator_name=bundle.get("best_model_name") or type(clf).__name__,
        artifact_path=path,
        checksum=sha256_of(path),
        metadata=metadata,
    )
