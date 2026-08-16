"""Weekly retraining: check the data, train, log to MLflow, register the model.

The tasks call into the project's own ``src`` package, which is mounted at PROJECT_ROOT and put
on PYTHONPATH by docker-compose. The Airflow image is built from ``airflow/Dockerfile`` so that
scikit-learn and MLflow are available to these tasks.
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

logger = logging.getLogger(__name__)

PROJECT_ROOT = os.getenv("PROJECT_ROOT", "/opt/airflow/project")
DATA_PATH = os.getenv(
    "TRAINING_DATA_PATH", os.path.join(PROJECT_ROOT, "data/processed/patients.csv")
)
MLFLOW_URI = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")

DEFAULT_ARGS = {
    "owner": "healthalliance",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=10),
    "email_on_failure": False,
}


def check_training_data(**context):
    """Fail the run early and clearly if the training data is not where it should be."""
    if not os.path.exists(DATA_PATH):
        raise FileNotFoundError(
            f"Training data not found at {DATA_PATH}. Run `dvc repro` in the repository, or "
            f"set TRAINING_DATA_PATH."
        )
    size = os.path.getsize(DATA_PATH)
    logger.info("Training data present: %s (%d bytes)", DATA_PATH, size)
    return size


def train_and_register(**context):
    """Run the training pipeline. It logs to MLflow and registers a new model version."""
    if PROJECT_ROOT not in sys.path:
        sys.path.insert(0, PROJECT_ROOT)
    from src.pipelines import run_training_pipeline

    result = run_training_pipeline(DATA_PATH, register=True, tracking_uri=MLFLOW_URI)
    logger.info(
        "run_id=%s roc_auc=%s registered=%s version=%s",
        result.run_id,
        result.metrics["roc_auc"],
        result.registered_model,
        result.model_version,
    )
    task_instance = context["task_instance"]
    task_instance.xcom_push(key="mlflow_run_id", value=result.run_id)
    task_instance.xcom_push(key="model_version", value=result.model_version)
    task_instance.xcom_push(key="roc_auc", value=result.metrics["roc_auc"])
    return result.run_id


def report_completion(**context):
    """Write the outcome to the task log so a run leaves a readable record."""
    task_instance = context["task_instance"]
    run_id = task_instance.xcom_pull(key="mlflow_run_id", task_ids="train_and_register")
    version = task_instance.xcom_pull(key="model_version", task_ids="train_and_register")
    roc_auc = task_instance.xcom_pull(key="roc_auc", task_ids="train_and_register")
    logger.info(
        "Retraining finished for %s: run_id=%s model_version=%s roc_auc=%s",
        context["ds"],
        run_id,
        version,
        roc_auc,
    )
    return {"run_id": run_id, "model_version": version, "roc_auc": roc_auc}


with DAG(
    dag_id="model_retraining",
    description="Weekly model retraining with MLflow tracking and model registration",
    schedule_interval="@weekly",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["training", "mlflow"],
) as dag:
    check = PythonOperator(task_id="check_training_data", python_callable=check_training_data)
    train = PythonOperator(task_id="train_and_register", python_callable=train_and_register)
    report = PythonOperator(task_id="report_completion", python_callable=report_completion)

    check >> train >> report
