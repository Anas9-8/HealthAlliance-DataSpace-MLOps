"""Train the readmission model.

With an MLflow tracking URI available the run goes through ``src.pipelines``, which logs the
parameters, metrics, classification report, feature importances and the serialised model, and
registers a new model version. Without one the script still trains, writes the model artefact
and writes metrics/train_metrics.json, so `dvc repro` does not need a tracking server.

    python scripts/train.py --data data/processed/patients.csv
    MLFLOW_TRACKING_URI=http://localhost:5050 python scripts/train.py \
        --data data/processed/patients.csv
"""

import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.data import (  # noqa: E402
    generate_training_data,
    load_patient_data,
    preprocess_features,
)
from src.models import save_model, train_model, write_metrics_file  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("train")

DEFAULT_MODEL_PATH = os.getenv("MODEL_OUTPUT_PATH", "models/readmission_model.pkl")
DEFAULT_METRICS_PATH = os.getenv("METRICS_OUTPUT_PATH", "metrics/train_metrics.json")
DEFAULT_SYNTHETIC = 1000


def load_csv(path):
    """Load a patient CSV in either the processed numeric format or the raw list format.

    The processed format already has ``num_conditions`` and ``num_medications`` columns. The raw
    format instead has comma-separated ``conditions`` and ``medications`` strings, which are
    counted here.
    """
    df = load_patient_data(path)
    if "conditions" in df.columns:
        df["num_conditions"] = df["conditions"].apply(
            lambda x: len([c for c in str(x).split(",") if c.strip()])
        )
    if "medications" in df.columns:
        df["num_medications"] = df["medications"].apply(
            lambda x: len([m for m in str(x).split(",") if m.strip()])
        )
    features = preprocess_features(df)
    features["readmitted"] = df["readmitted"].astype(int)
    return features


def _report(metrics):
    logger.info("ROC-AUC: %.4f  PR-AUC: %.4f", metrics["roc_auc"], metrics["pr_auc"])
    logger.info(
        "precision: %.4f  recall: %.4f  f1: %.4f",
        metrics["precision"],
        metrics["recall"],
        metrics["f1"],
    )
    for feat, imp in sorted(metrics["feature_importance"].items(), key=lambda x: -x[1]):
        logger.info("  %-25s %.4f", feat, imp)


def main():
    parser = argparse.ArgumentParser(description="Train the readmission risk model")
    parser.add_argument(
        "--data", default=None, help="Patient CSV file (omit to use synthetic data)"
    )
    parser.add_argument("--output", default=DEFAULT_MODEL_PATH)
    parser.add_argument("--metrics", default=DEFAULT_METRICS_PATH)
    parser.add_argument("--n-synthetic", type=int, default=DEFAULT_SYNTHETIC)
    parser.add_argument(
        "--mlflow-uri",
        default=os.getenv("MLFLOW_TRACKING_URI"),
        help="MLflow tracking URI. Defaults to $MLFLOW_TRACKING_URI. Omit to train without it.",
    )
    parser.add_argument(
        "--no-register",
        action="store_true",
        help="Log the run but do not create a new registered model version.",
    )
    args = parser.parse_args()

    if args.data and args.mlflow_uri:
        os.environ["MODEL_OUTPUT_PATH"] = args.output
        os.environ["METRICS_OUTPUT_PATH"] = args.metrics
        from src.pipelines import run_training_pipeline

        result = run_training_pipeline(
            args.data, register=not args.no_register, tracking_uri=args.mlflow_uri
        )
        _report(result.metrics)
        logger.info("MLflow run %s at %s", result.run_id, args.mlflow_uri)
        if result.model_version:
            logger.info("Registered %s version %s", result.registered_model, result.model_version)
        logger.info("Model saved to %s", args.output)
        return

    if args.data:
        logger.info("Loading data from %s", args.data)
        df = load_csv(args.data)
    else:
        logger.info("Generating %d synthetic patients", args.n_synthetic)
        df = generate_training_data(n_patients=args.n_synthetic, seed=42)

    logger.info(
        "readmitted=1: %d  readmitted=0: %d", df["readmitted"].sum(), (df["readmitted"] == 0).sum()
    )

    model, scaler, metrics = train_model(df)
    _report(metrics)

    save_model(model, scaler, args.output)
    logger.info("Model saved to %s", args.output)

    logger.info("Metrics written to %s", write_metrics_file(metrics, args.metrics))
    if not args.mlflow_uri:
        logger.info("No MLflow tracking URI given, so this run was not logged to MLflow.")


if __name__ == "__main__":
    main()
