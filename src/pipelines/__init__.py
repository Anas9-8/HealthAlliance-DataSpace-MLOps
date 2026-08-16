"""End-to-end training pipeline that logs to MLflow and registers the model.

One call does everything a training run should leave behind: the parameters it used, the
metrics it reached, the classification report, the feature importances, a metrics JSON that DVC
can track, and the serialised model registered under a version number the API can load by
reference.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import mlflow
import mlflow.sklearn
import pandas as pd
from mlflow.models.signature import infer_signature

from src.data import load_patient_data, preprocess_features
from src.models import (
    FEATURES,
    build_inference_pipeline,
    save_model,
    scalar_metrics,
    train_model,
    write_metrics_file,
)

logger = logging.getLogger(__name__)

MLFLOW_URI = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
EXPERIMENT = os.getenv("MLFLOW_EXPERIMENT_NAME", "healthalliance-readmission")
REGISTERED_MODEL_NAME = os.getenv("MLFLOW_REGISTERED_MODEL_NAME", "HealthAllianceReadmissionModel")
DATA_PATH_DEFAULT = os.getenv("TRAINING_DATA_PATH", "data/processed/patients.csv")
MODEL_PATH = os.getenv("MODEL_OUTPUT_PATH", "models/readmission_model.pkl")
METRICS_PATH = os.getenv("METRICS_OUTPUT_PATH", "metrics/train_metrics.json")


@dataclass
class TrainingRun:
    """What a completed training run produced."""

    run_id: str
    model_uri: str
    metrics: dict[str, Any]
    registered_model: str | None = None
    model_version: str | None = None


def _load_frame(data_path: str) -> pd.DataFrame:
    df = load_patient_data(data_path)
    features_df = preprocess_features(df)
    features_df["readmitted"] = df["readmitted"].astype(int).values
    return features_df


def run_training_pipeline(
    data_path: str = DATA_PATH_DEFAULT,
    register: bool = True,
    tracking_uri: str | None = None,
) -> TrainingRun:
    """Train on ``data_path``, log everything to MLflow and register the resulting model."""
    mlflow.set_tracking_uri(tracking_uri or MLFLOW_URI)
    mlflow.set_experiment(EXPERIMENT)

    features_df = _load_frame(data_path)
    run_name = f"training-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"

    with mlflow.start_run(run_name=run_name) as run:
        model, scaler, metrics = train_model(features_df)
        pipeline = build_inference_pipeline(model, scaler)

        mlflow.log_params(
            {
                "data_path": data_path,
                "n_samples": len(features_df),
                "features": ",".join(c for c in FEATURES if c in features_df.columns),
                "model_type": type(model).__name__,
                "n_estimators": model.n_estimators,
                "max_depth": model.max_depth,
                "random_state": model.random_state,
                "class_weight": model.class_weight,
                "test_size": 0.2,
            }
        )
        mlflow.log_metrics(scalar_metrics(metrics))
        mlflow.set_tag("data_path", data_path)

        with tempfile.TemporaryDirectory() as tmp:
            report_path = os.path.join(tmp, "classification_report.txt")
            with open(report_path, "w", encoding="utf-8") as f:
                f.write(metrics["classification_report"])
            mlflow.log_artifact(report_path)

            importance_path = os.path.join(tmp, "feature_importance.json")
            with open(importance_path, "w", encoding="utf-8") as f:
                json.dump(
                    {k: float(v) for k, v in metrics["feature_importance"].items()}, f, indent=2
                )
            mlflow.log_artifact(importance_path)

            confusion_path = os.path.join(tmp, "confusion_matrix.json")
            with open(confusion_path, "w", encoding="utf-8") as f:
                json.dump({"matrix": metrics["confusion_matrix"]}, f, indent=2)
            mlflow.log_artifact(confusion_path)

        sample = features_df[[c for c in FEATURES if c in features_df.columns]].head(5)
        signature = infer_signature(sample, pipeline.predict_proba(sample)[:, 1])

        mlflow.sklearn.log_model(
            pipeline,
            artifact_path="model",
            signature=signature,
            input_example=sample,
            registered_model_name=REGISTERED_MODEL_NAME if register else None,
        )

        save_model(model, scaler, MODEL_PATH)
        write_metrics_file(metrics, METRICS_PATH)

        run_id = run.info.run_id
        model_uri = f"runs:/{run_id}/model"

    version = None
    if register:
        version = _latest_version(REGISTERED_MODEL_NAME)

    logger.info(
        "Training done. ROC-AUC=%.4f run_id=%s registered=%s v%s",
        metrics["roc_auc"],
        run_id,
        REGISTERED_MODEL_NAME if register else "-",
        version,
    )
    return TrainingRun(
        run_id=run_id,
        model_uri=model_uri,
        metrics=metrics,
        registered_model=REGISTERED_MODEL_NAME if register else None,
        model_version=version,
    )


def _latest_version(name: str) -> str | None:
    """Return the highest version number currently registered under ``name``."""
    from mlflow.tracking import MlflowClient

    versions = MlflowClient().search_model_versions(f"name='{name}'")
    if not versions:
        return None
    return str(max(int(v.version) for v in versions))
