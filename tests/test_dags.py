"""DAG integrity tests.

Airflow is not part of requirements.txt, because installing it alongside the API's pinned
FastAPI and Pydantic is a dependency fight with no payoff. These tests therefore skip when
airflow is absent and run for real in the Airflow image, where CI executes them through
scripts/check_dags.py.
"""

import os

import pytest

# The repository has its own airflow/ directory, which shadows the package when the project
# root is on sys.path. Importing the submodule directly is what actually tells us whether the
# real Airflow distribution is installed.
airflow_models = pytest.importorskip(
    "airflow.models", reason="airflow is only installed in the Airflow image"
)
DagBag = airflow_models.DagBag

DAG_FOLDER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "airflow", "dags"
)
EXPECTED_DAG_IDS = {"fhir_data_ingestion", "model_retraining"}


@pytest.fixture(scope="module")
def dag_bag():
    return DagBag(dag_folder=DAG_FOLDER, include_examples=False)


def test_no_dag_has_an_import_error(dag_bag):
    assert dag_bag.import_errors == {}


def test_the_expected_dags_are_present(dag_bag):
    assert EXPECTED_DAG_IDS <= set(dag_bag.dag_ids)


@pytest.mark.parametrize("dag_id", sorted(EXPECTED_DAG_IDS))
def test_dag_is_valid_and_has_tasks(dag_bag, dag_id):
    dag = dag_bag.get_dag(dag_id)
    assert dag is not None
    assert len(dag.tasks) > 0
    dag.validate()


@pytest.mark.parametrize("dag_id", sorted(EXPECTED_DAG_IDS))
def test_dag_has_retries_and_an_owner(dag_bag, dag_id):
    dag = dag_bag.get_dag(dag_id)
    for task in dag.tasks:
        assert task.owner == "healthalliance"
        assert task.retries >= 1
