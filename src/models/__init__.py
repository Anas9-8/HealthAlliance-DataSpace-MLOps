"""Model training, inference and serialization for readmission risk."""

import pickle
from collections.abc import Mapping
from typing import Any

import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

FEATURES = ["age", "num_conditions", "num_medications", "recent_encounters", "gender_encoded"]

N_ESTIMATORS = 100
MAX_DEPTH = 10
RANDOM_STATE = 42
TEST_SIZE = 0.2


def train_model(
    df: pd.DataFrame, target: str = "readmitted"
) -> tuple[RandomForestClassifier, StandardScaler, dict[str, Any]]:
    """Train a RandomForest on the available feature columns.

    Returns the fitted model, the fitted scaler, and a metrics dict with keys
    ``roc_auc``, ``classification_report`` and ``feature_importance``.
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
            "classification_report": classification_report(y_test, y_pred),
            "feature_importance": dict(zip(cols, model.feature_importances_)),
        },
    )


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


def save_model(model: RandomForestClassifier, scaler: StandardScaler, path: str) -> None:
    """Pickle the model and scaler together to ``path``."""
    with open(path, "wb") as f:
        pickle.dump({"model": model, "scaler": scaler}, f)


def load_model(path: str) -> tuple[RandomForestClassifier, StandardScaler]:
    """Load a model and scaler previously written by :func:`save_model`."""
    with open(path, "rb") as f:
        data = pickle.load(f)
    return data["model"], data["scaler"]
