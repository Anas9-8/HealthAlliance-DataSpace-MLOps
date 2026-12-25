"""Daily FHIR ingestion from the three partner institutions.

The fetch step generates synthetic Patient resources. There is no live institution feed in this
repository, and that is stated in docs/LIMITATIONS.md. Everything after the fetch is real: the
records go through the project's FHIR validator, the accepted ones are written to the
S3-compatible store that docker-compose runs, and one structured row per accepted record is
written to PostgreSQL so the ingestion history can be queried.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.python import PythonOperator

logger = logging.getLogger(__name__)

PROJECT_ROOT = os.getenv("PROJECT_ROOT", "/opt/airflow/project")
INSTITUTIONS = ["klinik_a", "klinik_b", "klinik_c"]
RECORDS_PER_INSTITUTION = 5
MINIO_ENDPOINT = os.getenv("ONPREM_S3_ENDPOINT", "http://minio:9000")
BUCKET = os.getenv("ONPREM_S3_BUCKET", "healthalliance-onprem-data")
DATABASE_URL = os.getenv("DATABASE_URL", "")

DEFAULT_ARGS = {
    "owner": "healthalliance",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "email_on_failure": False,
}


def fetch_from_institutions(**context):
    """Stand-in for the institution FHIR endpoints. Generates one batch per institution.

    One record per batch is deliberately malformed so the validation step downstream has
    something to reject and the run shows both counts.
    """
    execution_date = context["ds"]
    results = {}
    for institution in INSTITUTIONS:
        records = [
            {
                "resourceType": "Patient",
                "id": f"{institution}-{execution_date}-{i}",
                "gender": "male" if i % 2 == 0 else "female",
                "birthDate": "1960-01-01",
            }
            for i in range(RECORDS_PER_INSTITUTION)
        ]
        records.append(
            {"resourceType": "Patient", "id": f"{institution}-{execution_date}-bad", "gender": "M"}
        )
        results[institution] = records
        logger.info("Fetched %d records from %s", len(records), institution)
    context["task_instance"].xcom_push(key="raw_records", value=results)
    return {k: len(v) for k, v in results.items()}


def validate_fhir(**context):
    """Reject records that are not valid FHIR R4 Patient resources, with the reason."""
    if PROJECT_ROOT not in sys.path:
        sys.path.insert(0, PROJECT_ROOT)
    from src.data import validate_fhir_patient

    raw = context["task_instance"].xcom_pull(key="raw_records", task_ids="fetch_from_institutions")
    validated = {}
    for institution, records in raw.items():
        accepted = []
        for record in records:
            problems = validate_fhir_patient(record)
            if problems:
                logger.warning("%s rejected %s: %s", institution, record.get("id"), problems)
            else:
                accepted.append(record)
        validated[institution] = accepted
        logger.info(
            "%s: %d accepted, %d rejected",
            institution,
            len(accepted),
            len(records) - len(accepted),
        )
    context["task_instance"].xcom_push(key="validated_records", value=validated)
    return {k: len(v) for k, v in validated.items()}


def store_to_s3(**context):
    """Write each institution's accepted records to the on-premise S3-compatible store."""
    import boto3
    from botocore.exceptions import ClientError

    validated = context["task_instance"].xcom_pull(
        key="validated_records", task_ids="validate_fhir"
    )
    execution_date = context["ds"]

    s3 = boto3.client(
        "s3",
        endpoint_url=MINIO_ENDPOINT,
        aws_access_key_id=os.getenv("ONPREM_S3_ACCESS_KEY", "minioadmin"),
        aws_secret_access_key=os.getenv("ONPREM_S3_SECRET_KEY", "minioadmin"),
    )

    try:
        s3.head_bucket(Bucket=BUCKET)
    except ClientError:
        logger.info("Creating bucket %s", BUCKET)
        s3.create_bucket(Bucket=BUCKET)

    written = {}
    for institution, records in validated.items():
        key = f"fhir/{institution}/{execution_date}/records.json"
        s3.put_object(
            Bucket=BUCKET, Key=key, Body=json.dumps(records), ContentType="application/json"
        )
        written[institution] = key
        logger.info("Wrote %d records to s3://%s/%s", len(records), BUCKET, key)
    return written


def verify_stored_objects(**context):
    """Read each object back out of the store, so the run proves the write landed."""
    import boto3

    written = context["task_instance"].xcom_pull(task_ids="store_to_s3")
    s3 = boto3.client(
        "s3",
        endpoint_url=MINIO_ENDPOINT,
        aws_access_key_id=os.getenv("ONPREM_S3_ACCESS_KEY", "minioadmin"),
        aws_secret_access_key=os.getenv("ONPREM_S3_SECRET_KEY", "minioadmin"),
    )
    totals = {}
    for institution, key in written.items():
        body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
        records = json.loads(body)
        totals[institution] = len(records)
        logger.info("Verified s3://%s/%s holds %d records", BUCKET, key, len(records))
    return totals


def index_in_postgres(**context):
    """Write one structured row per accepted record, linked to the object that holds it.

    The payload lives in the object store. This is the queryable index over it: which resource
    arrived, from which institution, on which run, and where the bytes are.

    The table is reflected rather than redeclared. The API owns the schema and creates it with
    SQLAlchemy 2 models; the Airflow image ships SQLAlchemy 1.4, so reflecting keeps one
    definition instead of two that can drift apart.
    """
    from sqlalchemy import MetaData, Table, create_engine
    from sqlalchemy.exc import NoSuchTableError

    if PROJECT_ROOT not in sys.path:
        sys.path.insert(0, PROJECT_ROOT)
    from src.data import payload_hash

    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set, so ingested records cannot be indexed.")

    task_instance = context["task_instance"]
    validated = task_instance.xcom_pull(key="validated_records", task_ids="validate_fhir")
    written = task_instance.xcom_pull(task_ids="store_to_s3")
    run_id = context["run_id"]

    engine = create_engine(DATABASE_URL)
    try:
        table = Table("ingested_records", MetaData(), autoload_with=engine)
    except NoSuchTableError as exc:
        raise RuntimeError(
            "The ingested_records table does not exist. The API creates the schema at "
            "startup; run `python scripts/init_db.py` against the same DATABASE_URL to "
            "create it without the API."
        ) from exc

    rows = [
        {
            "resource_type": record["resourceType"],
            "resource_id": record["id"],
            "institution_id": institution,
            "gender": record.get("gender"),
            "birth_date": record.get("birthDate"),
            "payload_hash": payload_hash(record),
            "object_key": written.get(institution),
            "source": "airflow",
            "received_by": f"dag:{run_id}",
            "received_at": datetime.now(timezone.utc),
        }
        for institution, records in validated.items()
        for record in records
    ]

    if not rows:
        logger.warning("No accepted records to index")
        return 0

    with engine.begin() as connection:
        connection.execute(table.insert(), rows)
    engine.dispose()

    logger.info("Indexed %d accepted records in PostgreSQL", len(rows))
    return len(rows)


with DAG(
    dag_id="fhir_data_ingestion",
    description="Daily FHIR data ingestion from Klinik A, Klinik B and Klinik C",
    schedule_interval="@daily",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["ingestion", "fhir"],
) as dag:
    fetch = PythonOperator(
        task_id="fetch_from_institutions", python_callable=fetch_from_institutions
    )
    validate = PythonOperator(task_id="validate_fhir", python_callable=validate_fhir)
    store = PythonOperator(task_id="store_to_s3", python_callable=store_to_s3)
    verify = PythonOperator(task_id="verify_stored_objects", python_callable=verify_stored_objects)
    index = PythonOperator(task_id="index_in_postgres", python_callable=index_in_postgres)

    fetch >> validate >> store >> verify >> index
