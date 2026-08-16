"""Train the readmission model from a CSV or synthetic data, with optional MLflow logging."""

import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.data import generate_training_data, load_patient_data, preprocess_features  # noqa: E402
from src.models import save_model, train_model  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("train")

DEFAULT_MODEL_PATH = os.getenv("MODEL_OUTPUT_PATH", "models/readmission_model.pkl")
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


def _log_to_mlflow(model, metrics, n_samples, mlflow_uri):
    import mlflow
    import mlflow.sklearn

    mlflow.set_tracking_uri(mlflow_uri)
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "healthalliance-readmission"))
    with mlflow.start_run():
        mlflow.log_params(
            {"model_type": "RandomForestClassifier", "n_estimators": 100, "n_samples": n_samples}
        )
        mlflow.log_metric("roc_auc", metrics["roc_auc"])
        for feat, imp in metrics["feature_importance"].items():
            mlflow.log_metric(f"importance_{feat}", imp)
        mlflow.sklearn.log_model(model, artifact_path="model")


def main():
    parser = argparse.ArgumentParser(description="Train the readmission risk model")
    parser.add_argument(
        "--data", default=None, help="Patient CSV file (omit to use synthetic data)"
    )
    parser.add_argument("--output", default=DEFAULT_MODEL_PATH)
    parser.add_argument("--n-synthetic", type=int, default=DEFAULT_SYNTHETIC)
    args = parser.parse_args()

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
    logger.info("ROC-AUC: %.4f", metrics["roc_auc"])
    for feat, imp in sorted(metrics["feature_importance"].items(), key=lambda x: -x[1]):
        logger.info("  %-25s %.4f", feat, imp)

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    save_model(model, scaler, args.output)
    logger.info("Model saved to %s", args.output)

    mlflow_uri = os.getenv("MLFLOW_TRACKING_URI")
    if mlflow_uri:
        # MLflow logging is best effort so a training run still succeeds when the server is down.
        try:
            _log_to_mlflow(model, metrics, len(df), mlflow_uri)
            logger.info("Logged to MLflow at %s", mlflow_uri)
        except Exception as exc:  # noqa: BLE001 - optional side channel, must not fail training
            logger.warning("MLflow logging skipped: %s", exc)


if __name__ == "__main__":
    main()
