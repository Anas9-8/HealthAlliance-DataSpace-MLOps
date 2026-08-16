import os
import tempfile

import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler

from src.models import (
    RiskModel,
    build_inference_pipeline,
    file_version,
    load_model,
    load_risk_model_from_file,
    predict_risk,
    risk_band,
    save_model,
    train_model,
)


def _sample_df(n=100, seed=42):
    rng = np.random.default_rng(seed)
    return pd.DataFrame(
        {
            "age": rng.integers(20, 90, n),
            "num_conditions": rng.integers(0, 8, n),
            "num_medications": rng.integers(0, 12, n),
            "recent_encounters": rng.integers(0, 10, n),
            "gender_encoded": rng.integers(0, 2, n),
            "readmitted": rng.integers(0, 2, n),
        }
    )


def test_train_model_returns_correct_types():
    model, scaler, metrics = train_model(_sample_df())
    assert isinstance(model, RandomForestClassifier)
    assert isinstance(scaler, StandardScaler)
    assert isinstance(metrics, dict)


def test_train_model_metrics_keys():
    _, _, metrics = train_model(_sample_df())
    assert "roc_auc" in metrics
    assert "classification_report" in metrics
    assert "feature_importance" in metrics


def test_train_model_roc_auc_in_valid_range():
    _, _, metrics = train_model(_sample_df(200))
    assert 0.0 <= metrics["roc_auc"] <= 1.0


def test_train_model_feature_importance_sums_to_one():
    _, _, metrics = train_model(_sample_df(200))
    assert abs(sum(metrics["feature_importance"].values()) - 1.0) < 1e-6


def test_train_model_raises_when_target_missing():
    df = _sample_df().drop(columns=["readmitted"])
    with pytest.raises(ValueError, match="Target column"):
        train_model(df)


def test_train_model_raises_when_no_feature_columns():
    df = pd.DataFrame({"readmitted": [0, 1, 0, 1]})
    with pytest.raises(ValueError, match="No known feature columns"):
        train_model(df)


def test_predict_risk_returns_float():
    model, scaler, _ = train_model(_sample_df())
    features = {
        "age": 70,
        "num_conditions": 3,
        "num_medications": 6,
        "recent_encounters": 4,
        "gender_encoded": 1,
    }
    result = predict_risk(model, scaler, features)
    assert isinstance(result, float)
    assert 0.0 <= result <= 1.0


def test_predict_risk_missing_features_default_to_zero():
    model, scaler, _ = train_model(_sample_df())
    result = predict_risk(model, scaler, {"age": 65})
    assert 0.0 <= result <= 1.0


def test_save_load_model_roundtrip():
    model, scaler, _ = train_model(_sample_df())
    features = {
        "age": 65,
        "num_conditions": 2,
        "num_medications": 3,
        "recent_encounters": 2,
        "gender_encoded": 0,
    }

    with tempfile.NamedTemporaryFile(suffix=".pkl", delete=False) as f:
        path = f.name
    try:
        save_model(model, scaler, path)
        loaded_model, loaded_scaler = load_model(path)
        assert isinstance(loaded_model, RandomForestClassifier)
        assert (
            abs(
                predict_risk(model, scaler, features)
                - predict_risk(loaded_model, loaded_scaler, features)
            )
            < 1e-9
        )
    finally:
        os.unlink(path)


def test_train_model_reports_the_wider_metric_set():
    _, _, metrics = train_model(_sample_df(200))
    for key in ("pr_auc", "precision", "recall", "f1", "confusion_matrix", "n_train", "n_test"):
        assert key in metrics


def test_inference_pipeline_matches_scaler_plus_model():
    model, scaler, _ = train_model(_sample_df(200))
    features = {
        "age": 70,
        "num_conditions": 3,
        "num_medications": 6,
        "recent_encounters": 4,
        "gender_encoded": 1,
    }
    risk_model = RiskModel(estimator=build_inference_pipeline(model, scaler))
    assert abs(risk_model.predict_proba(features) - predict_risk(model, scaler, features)) < 1e-12


def test_risk_model_predict_returns_a_class():
    model, scaler, _ = train_model(_sample_df(200))
    risk_model = RiskModel(estimator=build_inference_pipeline(model, scaler))
    assert risk_model.predict({"age": 70}) in (0, 1)


@pytest.mark.parametrize(
    "probability,expected",
    [(0.0, "LOW"), (0.29, "LOW"), (0.3, "MEDIUM"), (0.59, "MEDIUM"), (0.6, "HIGH"), (1.0, "HIGH")],
)
def test_risk_band_cut_points(probability, expected):
    assert risk_band(probability) == expected


def test_load_risk_model_from_file_records_a_content_version():
    model, scaler, _ = train_model(_sample_df())
    with tempfile.NamedTemporaryFile(suffix=".pkl", delete=False) as f:
        path = f.name
    try:
        save_model(model, scaler, path)
        loaded = load_risk_model_from_file(path)
        assert loaded.version.startswith("sha256:")
        assert loaded.version == file_version(path)
        assert loaded.source == f"file:{path}"
    finally:
        os.unlink(path)


def test_model_version_changes_when_the_artefact_changes():
    with tempfile.NamedTemporaryFile(suffix=".pkl", delete=False) as f:
        path = f.name
    try:
        model_a, scaler_a, _ = train_model(_sample_df(seed=1))
        save_model(model_a, scaler_a, path)
        version_a = file_version(path)

        model_b, scaler_b, _ = train_model(_sample_df(seed=2))
        save_model(model_b, scaler_b, path)
        assert file_version(path) != version_a
    finally:
        os.unlink(path)
