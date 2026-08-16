"""Model training, inference and serialization for readmission risk."""

import hashlib
import json
import logging
import os
import pickle
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)

FEATURES = ["age", "num_conditions", "num_medications", "recent_encounters", "gender_encoded"]

N_ESTIMATORS = 100
MAX_DEPTH = 10
RANDOM_STATE = 42
TEST_SIZE = 0.2

# Risk bands applied to the model's predicted probability. They are cut points on the model
# score, not calibrated probabilities of readmission in the population, because the classifier
# is fitted with class_weight="balanced". See docs/LIMITATIONS.md.
RISK_MEDIUM_CUTOFF = 0.30
RISK_HIGH_CUTOFF = 0.60


def train_model(
    df: pd.DataFrame, target: str = "readmitted"
) -> tuple[RandomForestClassifier, StandardScaler, dict[str, Any]]:
    """Train a RandomForest on the available feature columns.

    Returns the fitted model, the fitted scaler, and a metrics dict with keys ``roc_auc``,
    ``pr_auc``, ``precision``, ``recall``, ``f1``, ``n_train``, ``n_test``,
    ``classification_report``, ``confusion_matrix`` and ``feature_importance``.
    """
    cols = [c for c in FEATURES if c in df.columns]
    if not cols:
        raise ValueError(f"No known feature columns present. Expected any of {FEATURES}.")
    if target not in df.columns:
        raise ValueError(f"Target column '{target}' is missing from the training frame.")

    X, y = df[cols], df[target]
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_SIZE, random_state=RANDOM_STATE, stratify=y
    )

    scaler = StandardScaler()
    X_train_s = scaler.fit_transform(X_train)
    X_test_s = scaler.transform(X_test)

    model = RandomForestClassifier(
        n_estimators=N_ESTIMATORS,
        max_depth=MAX_DEPTH,
        random_state=RANDOM_STATE,
        class_weight="balanced",
    )
    model.fit(X_train_s, y_train)

    y_pred = model.predict(X_test_s)
    y_prob = model.predict_proba(X_test_s)[:, 1]

    return (
        model,
        scaler,
        {
            "roc_auc": round(roc_auc_score(y_test, y_prob), 4),
            "pr_auc": round(average_precision_score(y_test, y_prob), 4),
            "precision": round(precision_score(y_test, y_pred, zero_division=0), 4),
            "recall": round(recall_score(y_test, y_pred, zero_division=0), 4),
            "f1": round(f1_score(y_test, y_pred, zero_division=0), 4),
            "n_train": int(len(X_train)),
            "n_test": int(len(X_test)),
            "positive_rate": round(float(y.mean()), 4),
            "classification_report": classification_report(y_test, y_pred),
            "confusion_matrix": confusion_matrix(y_test, y_pred).tolist(),
            "feature_importance": dict(zip(cols, model.feature_importances_)),
        },
    )


def build_inference_pipeline(model: RandomForestClassifier, scaler: StandardScaler) -> Pipeline:
    """Combine a fitted scaler and a fitted classifier into one estimator.

    The pipeline is what gets logged to MLflow, so an artefact pulled from the registry carries
    its own preprocessing and cannot be used with the wrong scaler.
    """
    return Pipeline([("scaler", scaler), ("classifier", model)])


def predict_risk(
    model: RandomForestClassifier, scaler: StandardScaler, features: Mapping[str, float]
) -> float:
    """Return the model's readmission probability for a single feature dict.

    Missing features default to zero so the caller need not supply every column.
    """
    cols = list(getattr(scaler, "feature_names_in_", FEATURES))
    row = {col: [features.get(col, 0)] for col in cols}
    X = scaler.transform(pd.DataFrame(row, columns=cols))
    return float(model.predict_proba(X)[0][1])


def risk_band(probability: float) -> str:
    """Map a model probability onto the LOW / MEDIUM / HIGH band."""
    if probability < RISK_MEDIUM_CUTOFF:
        return "LOW"
    if probability < RISK_HIGH_CUTOFF:
        return "MEDIUM"
    return "HIGH"


@dataclass
class RiskModel:
    """A loaded model plus the metadata needed to say which model produced a prediction.

    ``estimator`` is anything exposing ``predict`` and ``predict_proba`` over a DataFrame whose
    columns are ``features``. That is either a scaler+classifier pipeline built locally or a
    model pulled from the MLflow registry.
    """

    estimator: Any
    features: list[str] = field(default_factory=lambda: list(FEATURES))
    version: str = "unknown"
    source: str = "unknown"
    roc_auc: float | None = None

    def _frame(self, features: Mapping[str, float]) -> pd.DataFrame:
        return pd.DataFrame({col: [features.get(col, 0)] for col in self.features})

    def predict_proba(self, features: Mapping[str, float]) -> float:
        """Probability of 30-day readmission for one patient."""
        return float(self.estimator.predict_proba(self._frame(features))[0][1])

    def predict(self, features: Mapping[str, float]) -> int:
        """The model's hard class decision for one patient (0 or 1)."""
        return int(self.estimator.predict(self._frame(features))[0])


def file_version(path: str) -> str:
    """Short content hash of a model file, used as its version string."""
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()[:12]}"


def save_model(model: RandomForestClassifier, scaler: StandardScaler, path: str) -> None:
    """Pickle the model and scaler together to ``path``."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        pickle.dump({"model": model, "scaler": scaler}, f)


def load_model(path: str) -> tuple[RandomForestClassifier, StandardScaler]:
    """Load a model and scaler previously written by :func:`save_model`."""
    with open(path, "rb") as f:
        data = pickle.load(f)
    return data["model"], data["scaler"]


def load_risk_model_from_file(path: str, roc_auc: float | None = None) -> RiskModel:
    """Build a :class:`RiskModel` from a pickle written by :func:`save_model`."""
    model, scaler = load_model(path)
    return RiskModel(
        estimator=build_inference_pipeline(model, scaler),
        features=list(getattr(scaler, "feature_names_in_", FEATURES)),
        version=file_version(path),
        source=f"file:{path}",
        roc_auc=roc_auc,
    )


def load_risk_model_from_registry(model_uri: str, tracking_uri: str | None = None) -> RiskModel:
    """Load a registered model from MLflow, for example ``models:/Name/Production``.

    Raises whatever MLflow raises when the registry or the version is unavailable. Callers are
    expected to fall back to a local artefact.
    """
    import mlflow

    if tracking_uri:
        mlflow.set_tracking_uri(tracking_uri)
    estimator = mlflow.sklearn.load_model(model_uri)
    return RiskModel(
        estimator=estimator,
        features=list(FEATURES),
        version=model_uri,
        source="mlflow-registry",
        roc_auc=None,
    )


def scalar_metrics(metrics: dict[str, Any]) -> dict[str, float]:
    """The numeric part of a metrics dict, flattened so MLflow and DVC can both read it."""
    flat = {
        key: float(metrics[key])
        for key in ("roc_auc", "pr_auc", "precision", "recall", "f1", "positive_rate")
        if key in metrics
    }
    flat.update(
        {
            f"importance_{name}": float(value)
            for name, value in metrics["feature_importance"].items()
        }
    )
    flat["n_train"] = float(metrics["n_train"])
    flat["n_test"] = float(metrics["n_test"])
    return flat


def write_metrics_file(metrics: dict[str, Any], path: str) -> str:
    """Write the scalar metrics to JSON so `dvc metrics show` can read them."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    payload: dict[str, Any] = dict(scalar_metrics(metrics))
    payload["confusion_matrix"] = metrics["confusion_matrix"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    return path
