"""The MLflow training pipeline, exercised against a throwaway local tracking store.

A SQLite tracking URI is used because the MLflow model registry needs a database-backed store.
No server and no network are involved, so this runs in CI exactly as it runs locally.
"""

import json
import os

import numpy as np
import pandas as pd
import pytest

import src.pipelines as pipelines
from src.pipelines import run_training_pipeline


@pytest.fixture
def training_csv(tmp_path):
    rng = np.random.default_rng(7)
    n = 400
    encounters = rng.integers(0, 8, n)
    frame = pd.DataFrame(
        {
            "age": rng.integers(20, 90, n),
            "gender": rng.choice(["male", "female"], n),
            "num_conditions": rng.integers(0, 10, n),
            "num_medications": rng.integers(0, 25, n),
            "recent_encounters": encounters,
            "readmitted": (encounters > 3).astype(int),
        }
    )
    path = tmp_path / "patients.csv"
    frame.to_csv(path, index=False)
    return str(path)


@pytest.fixture
def local_mlflow(tmp_path, monkeypatch):
    """Point the pipeline at a private tracking store and private output paths."""
    monkeypatch.setattr(pipelines, "MODEL_PATH", str(tmp_path / "model.pkl"))
    monkeypatch.setattr(pipelines, "METRICS_PATH", str(tmp_path / "metrics.json"))
    monkeypatch.setattr(pipelines, "EXPERIMENT", "test-experiment")
    monkeypatch.setattr(pipelines, "REGISTERED_MODEL_NAME", "TestReadmissionModel")
    monkeypatch.chdir(tmp_path)
    return f"sqlite:///{tmp_path / 'mlflow.db'}"


def _client(tracking_uri):
    from mlflow.tracking import MlflowClient

    return MlflowClient(tracking_uri=tracking_uri)


def test_run_logs_parameters_metrics_and_artifacts(training_csv, local_mlflow, tmp_path):
    result = run_training_pipeline(training_csv, register=True, tracking_uri=local_mlflow)

    client = _client(local_mlflow)
    run = client.get_run(result.run_id)

    assert run.data.params["model_type"] == "RandomForestClassifier"
    assert run.data.params["n_estimators"] == "100"
    assert run.data.params["data_path"] == training_csv

    for metric in ("roc_auc", "pr_auc", "precision", "recall", "f1"):
        assert metric in run.data.metrics
    assert 0.0 <= run.data.metrics["roc_auc"] <= 1.0
    assert any(k.startswith("importance_") for k in run.data.metrics)

    artifacts = {a.path for a in client.list_artifacts(result.run_id)}
    assert {"classification_report.txt", "feature_importance.json", "confusion_matrix.json"} <= (
        artifacts
    )
    assert "model" in artifacts


def test_run_registers_a_model_version(training_csv, local_mlflow):
    result = run_training_pipeline(training_csv, register=True, tracking_uri=local_mlflow)
    assert result.registered_model == "TestReadmissionModel"
    assert result.model_version == "1"

    versions = _client(local_mlflow).search_model_versions("name='TestReadmissionModel'")
    assert len(versions) == 1


def test_second_run_creates_a_second_version(training_csv, local_mlflow):
    run_training_pipeline(training_csv, register=True, tracking_uri=local_mlflow)
    second = run_training_pipeline(training_csv, register=True, tracking_uri=local_mlflow)
    assert second.model_version == "2"


def test_run_writes_the_model_and_metrics_files(training_csv, local_mlflow, tmp_path):
    run_training_pipeline(training_csv, register=False, tracking_uri=local_mlflow)

    assert os.path.exists(tmp_path / "model.pkl")
    payload = json.loads((tmp_path / "metrics.json").read_text())
    assert "roc_auc" in payload
    assert "confusion_matrix" in payload


def test_registered_model_can_be_loaded_and_scored(training_csv, local_mlflow):
    from src.models import load_risk_model_from_registry

    result = run_training_pipeline(training_csv, register=True, tracking_uri=local_mlflow)
    risk_model = load_risk_model_from_registry(
        f"models:/{result.registered_model}/{result.model_version}", local_mlflow
    )
    probability = risk_model.predict_proba(
        {
            "age": 70,
            "num_conditions": 4,
            "num_medications": 12,
            "recent_encounters": 6,
            "gender_encoded": 1,
        }
    )
    assert 0.0 <= probability <= 1.0
    assert risk_model.source == "mlflow-registry"
