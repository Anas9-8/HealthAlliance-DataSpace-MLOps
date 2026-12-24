# HealthAlliance DataSpace MLOps

A demonstration of the whole path around a prediction model: prepare data, train, keep versions, answer requests, record every answer and watch the service. The example predicts whether a patient comes back to hospital within 30 days, using a public dataset.

[![100 decision trees as a 3D forest, each showing its real vote](docs/bild.jpg)](https://anas9-8.github.io/healthalliance/)

**[Try it in your browser](https://anas9-8.github.io/healthalliance/)** (German and English, nothing to install)

![Flow from input to output](docs/ablauf.svg)

**Please read this first:** the model is weak (ROC-AUC 0.63, where 0.5 is guessing) and not usable for real patients. The value of the project is the path around the model. The prediction service is not deployed anywhere, it is not a federated system, and it is not certified for data protection. The institution names in the code are only examples, there is no cooperation with them.

This project was built with the help of AI tools. Simple explanation in German: [ERKLAERUNG.md](ERKLAERUNG.md).

## The problem

Hospitals want to know which patients are likely to be readmitted soon after discharge, so they
can follow up early. Patient data is sensitive and sits in separate institutions, so a shared
model has to be built carefully. This project models that setting with a public dataset and a
service that scores individual patients.

## How it works

A FastAPI service loads a trained scikit-learn model and scores patient records. The score
returned is the model's predicted probability. Every prediction is written to PostgreSQL with
the version of the model that produced it, which is what makes the endpoint auditable. A React
dashboard calls the API. Prometheus scrapes API metrics and Grafana charts them.

The path from data to a served prediction:

1. `dvc repro` runs three stages: download the UCI source, reduce it to
   `data/processed/patients.csv`, then train.
2. Training logs parameters, metrics, the classification report, the feature importances and the
   model to MLflow, and registers a new version of `HealthAllianceReadmissionModel`.
3. The API loads either that registered version, through `MODEL_URI`, or the local artefact.
4. `POST /api/v1/predict` calls `predict_proba` and `predict`, derives the risk band from that
   probability, writes the audit row, and returns the result.
5. Prometheus scrapes the metrics port. Grafana visualises them.

## Quick start

Three commands. The API trains on the bundled CSV at first start, and stores its state in a
local SQLite file, so no external services are required.

```
make setup
make test
make run
```

`make setup` also writes a `.env` with a generated `JWT_SECRET`. The API refuses to start
without one.

Then, in another shell:

```
curl http://localhost:8000/health
curl http://localhost:8000/health/ready
```

Interactive API docs are at `http://localhost:8000/docs`.

## The full stack

```
make up
```

This builds and starts 8 services: the API, the React frontend, PostgreSQL, MLflow, Prometheus,
Grafana, MinIO and Airflow. Open `http://localhost:5173` and sign in with `admin` / `admin123`.

With the stack running:

```
# a prediction, recorded in PostgreSQL
curl -X POST http://localhost:8000/api/v1/predict \
  -H 'Content-Type: application/json' -H 'X-API-Key: dev-key-dkfz' \
  -d '{"patient_id":"P1","age":75,"gender":"male","conditions":["diabetes"],
       "medications":["metformin"],"recent_encounters":3,"institution_id":"dkfz"}'

# a real training run, logged and registered in MLflow at http://localhost:5050
MLFLOW_TRACKING_URI=http://localhost:5050 make train

# the DAGs
docker compose exec airflow python /opt/airflow/project/scripts/check_dags.py
docker compose exec airflow airflow dags test model_retraining 2024-01-01
```

Other targets: `make test-postgres` runs the suite against PostgreSQL, `make dvc-repro`
reproduces the data and training pipeline, `make k8s-validate` validates every Kubernetes
manifest, `scripts/kind_smoke.sh` applies them to a throwaway cluster, `make tf-validate`
checks the Terraform, `make ci-lint` lints the workflows, and `make lint` runs Black, Flake8
and Mypy.

## What is verified

Every number here was produced by running the code. Full detail with pointers is in
[docs/VERIFIED_FACTS.md](docs/VERIFIED_FACTS.md).

- The dataset has 101,763 rows. The 30-day readmission rate is 11.16 percent.
- The model is a RandomForest with 100 trees and `max_depth=10`, evaluated on an 80/20
  stratified split. ROC-AUC is 0.6319 and PR-AUC is 0.1880.
- The prediction endpoint returns the model's probability. The risk band is a cut point on that
  same probability. Nothing else computes a score.
- Every prediction is written to the database with its model version. A failed write returns
  503 rather than a silent success.
- Passwords are bcrypt hashed at cost 12. `JWT_SECRET` has no default and the API will not start
  without it.
- FHIR Patient records are validated against the generated R4B `Patient` StructureDefinition,
  plus the AdministrativeGender binding and a documented ingestion profile, and rejected with
  the specific reason and the layer that rejected them.
- Every accepted record is indexed in PostgreSQL with a link to the object holding its payload.
  Rejected records are indexed nowhere.
- Two MLflow runs and two registered model versions exist, one from the CLI and one from the
  Airflow DAG.
- Prometheus scrapes the API and holds the project metrics, with 4 alert rules loaded and
  evaluating. Rules needing exporters that are not deployed are disabled rather than left
  looking operational.
- The autoscaler is exercised, not just declared: the kind run installs metrics-server, drives
  load at the prediction endpoint, and fails unless the HPA raises the replica count. The last
  run scaled from 2 to 3.
- Both Airflow DAGs parse and have been run end to end with state `success`.
- kubeconform validates 24 Kubernetes resources across 13 files with zero errors, and CI then
  applies every manifest to an ephemeral kind cluster where the API reaches a ready state and
  answers `/health/ready` against the PostgreSQL running beside it. Nothing is deployed to a
  persistent or cloud cluster.
- The Terraform is formatted, valid and tflint clean in CI. It has never been applied, and no
  plan has been run against real infrastructure.
- The suite has 214 tests. 208 pass in the project virtualenv and 6 DAG integrity cases run in
  the Airflow image. Line coverage of `src` is 89 percent.
- The API exposes 17 routes and 6 custom Prometheus metrics.

## Design decisions

The significant choices, with alternatives and trade-offs, are in
[docs/DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md). The main ones: serve the model rather than
a rule and accept its modest accuracy, make the database required so the audit trail is real,
fail a prediction whose audit row cannot be written, require `JWT_SECRET` from the environment,
log the model to MLflow as a scaler and classifier pipeline, and grant the API's Kubernetes
ServiceAccount nothing at all.

## Limitations

Read [docs/LIMITATIONS.md](docs/LIMITATIONS.md) before drawing conclusions. In short:

- The model is weak. ROC-AUC 0.6319 with five coarse features is not clinically useful, and the
  probabilities are not calibrated.
- The data is US hospital data from 1999 to 2008. There is no live institution feed. The
  ingestion DAG generates synthetic FHIR records.
- FHIR validation covers the base R4B Patient resource. It consults no terminology server,
  applies no profile beyond the base definition, and evaluates no FHIRPath invariant.
- Airflow runs standalone on SQLite with the SequentialExecutor, which is a development
  topology.
- The Kubernetes manifests are applied to a throwaway kind cluster in CI, not to a persistent
  or cloud cluster. The Terraform is validated but has never been applied. There is no live URL
  and no uptime to report. The compliance documents describe intended handling, not an audited
  system.

## Data versioning

DVC drives the pipeline. See [docs/data_versioning.md](docs/data_versioning.md) for the stages,
what is cached, and how to switch the remote to MinIO or S3.

## Tech stack

- API: FastAPI, Pydantic v2, Uvicorn
- ML: scikit-learn, pandas, numpy
- Experiment tracking and registry: MLflow
- Data versioning: DVC
- Orchestration: Apache Airflow
- Database: PostgreSQL with SQLAlchemy 2
- Frontend: React, TypeScript, Vite, Tailwind CSS
- Monitoring: Prometheus, Grafana
- Storage: MinIO
- Containers and infrastructure: Docker Compose, Kubernetes manifests, Terraform
- CI: GitHub Actions

## Project structure

```
src/api/          FastAPI app: routes, auth, metrics middleware
src/auth/         Password hashing, JWT issuing, seeded accounts
src/db/           SQLAlchemy engine, schema and sessions
src/models/       RandomForest training, inference, serialization
src/data/         FHIR validation and feature engineering
src/pipelines/    Training pipeline with MLflow logging and registration
src/monitoring/   Prometheus metric definitions
frontend/         React dashboard
tests/            Pytest suite
scripts/          Data preparation, training, DAG and manifest checks
airflow/          DAGs and the Airflow image
k8s/              Kubernetes manifests, including RBAC
infra/terraform/  AWS infrastructure files
docs/             Architecture, compliance, and the verification documents
```

## License

[MIT](LICENSE)
