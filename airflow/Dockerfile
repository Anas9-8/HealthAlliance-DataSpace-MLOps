FROM apache/airflow:2.8.0-python3.11

# The DAG tasks call into the project's own src package, so the Airflow image needs the same
# ML and data libraries as the API. Only what the DAGs actually import is installed here, at
# the same versions as requirements.txt, so a model pickled by a DAG loads in the API.
COPY airflow/requirements-airflow.txt /tmp/requirements-airflow.txt
RUN pip install --no-cache-dir -r /tmp/requirements-airflow.txt

ENV PYTHONPATH=/opt/airflow/project
ENV PROJECT_ROOT=/opt/airflow/project
