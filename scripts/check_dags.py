"""Fail if any Airflow DAG cannot be parsed.

Run it inside the Airflow image, where the airflow package is installed:

    docker compose run --rm --no-deps airflow python /opt/airflow/project/scripts/check_dags.py

Exits non-zero when a DAG file raises on import, when no DAG is found, or when a DAG has a
cycle. tests/test_dags.py runs the same checks from pytest when airflow is importable.
"""

import os
import sys

DAG_FOLDER = os.getenv(
    "DAG_FOLDER", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "airflow", "dags")
)
EXPECTED_DAG_IDS = {"fhir_data_ingestion", "model_retraining"}


def main() -> int:
    from airflow.models import DagBag

    dag_bag = DagBag(dag_folder=DAG_FOLDER, include_examples=False)

    if dag_bag.import_errors:
        for filename, error in dag_bag.import_errors.items():
            print(f"IMPORT ERROR {filename}\n{error}", file=sys.stderr)
        return 1

    found = set(dag_bag.dag_ids)
    missing = EXPECTED_DAG_IDS - found
    if missing:
        print(f"Missing expected DAGs: {sorted(missing)}", file=sys.stderr)
        return 1

    for dag_id in sorted(found):
        # dag_bag.dags is the parsed result. get_dag() would query the Airflow metadata
        # database, which a parse check has no reason to need.
        dag = dag_bag.dags[dag_id]
        dag.validate()
        print(f"OK {dag_id}: {len(dag.tasks)} tasks, schedule {dag.schedule_interval}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
