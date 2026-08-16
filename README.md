# HealthAlliance DataSpace MLOps

[![Tests](https://img.shields.io/badge/tests-49%20passing-brightgreen)](tests/)
[![Python](https://img.shields.io/badge/python-3.10-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)

A demonstration MLOps platform that predicts 30-day hospital readmission risk and shows how a
prediction service, metrics, and cloud deployment code fit together. It is aimed at engineers
reviewing the author's work.

## The problem

Hospitals want to know which patients are likely to be readmitted soon after discharge, so they
can follow up early. Patient data is sensitive and sits in separate institutions, so a shared
model has to be built carefully. This project models that setting with a public dataset and a
service that scores individual patients.

## How it works

A FastAPI service loads a scikit-learn model and scores patient records. On first start it trains
the model from a processed CSV, then caches it to disk. A React dashboard calls the API to log in,
submit patients, and view service health. Prometheus scrapes API metrics and Grafana charts them.
Airflow, MLflow, MinIO, and PostgreSQL run alongside in Docker Compose to represent the wider
pipeline.

Data flow:

1. The processed dataset `data/processed/patients.csv` is derived from the UCI Diabetes dataset
   by `scripts/prepare_data.py`.
2. `train_model` fits a RandomForest and reports ROC-AUC and feature importances.
3. The API serves `POST /api/v1/predict`, which returns a rule-based risk score plus a
   model-derived confidence value.
4. The API exposes Prometheus metrics on a second port, and Grafana visualises them.

## Quick start

The API trains on the bundled CSV at first start, so no external services are required.

```
make setup
make test
make run
```

Then, in another shell:

```
curl http://localhost:8000/health
```

Interactive API docs are at `http://localhost:8000/docs`. To bring up the full stack (API,
frontend, PostgreSQL, MLflow, Prometheus, Grafana, MinIO, Airflow), run `docker compose up -d
--build` and open `http://localhost:5173`. Demo login: `admin` / `admin123`.

## What is verified

These facts were checked by running the code. Full detail with pointers is in
[docs/VERIFIED_FACTS.md](docs/VERIFIED_FACTS.md).

- The dataset has 101,763 rows. The 30-day readmission rate is 11.16 percent.
- The model is a RandomForest with 100 trees and `max_depth=10`, evaluated on an 80/20 stratified
  split. ROC-AUC is 0.63.
- Feature importance order is recent_encounters, num_medications, age, num_conditions,
  gender_encoded.
- The prediction endpoint returns a rule-based score. The model supplies the confidence value.
- The test suite has 49 tests and all pass. Line coverage of `src` is 71 percent.
- The API exposes 14 routes and 6 custom Prometheus metrics.
- Authentication accepts an API key or a JWT. Admin routes enforce the role.

## Design decisions

The significant choices, with alternatives and trade-offs, are in
[docs/DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md). The main ones: train on real data and accept
a modest metric, keep the prediction rule transparent while the model supplies confidence, train
at startup so a checkout runs with no external services, and accept either an API key or a JWT.

## Limitations

Read [docs/LIMITATIONS.md](docs/LIMITATIONS.md) before drawing conclusions. In short:

- The prediction endpoint is rule-based, not model inference.
- Users and state are in memory and reset on restart. Passwords are compared in plain text.
- The API does not connect to a database, and DVC is referenced but not configured.
- The Kubernetes and Terraform code is not applied or validated here. There is no live
  deployment. The compliance documents describe intended handling, not an audited system.
- Institution patient counts in the API are hardcoded placeholders.

## Tech stack

- API: FastAPI, Pydantic v2, Uvicorn
- ML: scikit-learn, pandas, numpy
- Experiment tracking: MLflow
- Orchestration: Apache Airflow
- Frontend: React, TypeScript, Vite, Tailwind CSS
- Monitoring: Prometheus, Grafana
- Storage: PostgreSQL, MinIO
- Containers and infrastructure: Docker Compose, Kubernetes manifests, Terraform
- CI: GitHub Actions

## Project structure

```
src/api/          FastAPI app: routes, auth, metrics middleware
src/models/       RandomForest training, inference, serialization
src/data/         FHIR validation and feature engineering
src/pipelines/    Training pipeline with MLflow logging
src/monitoring/   Prometheus metric definitions
frontend/         React dashboard
tests/            Pytest suite
scripts/          Data preparation and training scripts
airflow/dags/     Ingestion and retraining DAGs
k8s/              Kubernetes manifests
infra/terraform/  AWS infrastructure files
docs/             Architecture, compliance, and this audit's documents
```

## License

[MIT](LICENSE)
