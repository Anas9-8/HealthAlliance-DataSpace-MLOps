# Verified Facts

Every statement here was checked against the code or produced by running it on the
`audit/hardening` branch. Each entry points to where it can be re-checked. Use only these
statements when describing the project.

## Dataset

- The processed dataset `data/processed/patients.csv` has 101,763 rows.
  Check: `wc -l data/processed/patients.csv` gives 101,764 including the header.
- Columns are `age, gender, num_conditions, num_medications, recent_encounters, readmitted`.
  Check: header of the CSV.
- The 30-day readmission rate in the data is 11.16 percent (positive class).
  Check: `df["readmitted"].mean()` on the CSV.
- The data derives from the UCI Diabetes 130-US Hospitals dataset (id 296).
  Check: `scripts/prepare_data.py` fetches it with `ucimlrepo` and maps the columns.
- The raw source has 101,766 records; 101,763 remain after keeping Male/Female rows and
  dropping missing values. Check: the filtering in `scripts/prepare_data.py::process`.

## Model

- The model is a scikit-learn `RandomForestClassifier` with 100 trees, `max_depth=10`,
  `class_weight="balanced"`, `random_state=42`.
  Check: constants and `train_model` in `src/models/__init__.py`.
- Evaluation uses an 80/20 stratified train/test split.
  Check: `train_test_split(..., test_size=0.2, stratify=y)` in `src/models/__init__.py`.
- Trained on the full dataset, ROC-AUC is 0.6319, which rounds to 0.63.
  Check: run `train_model` on the CSV, or read the API log line "Model trained. ROC-AUC=0.6319".
- Feature importances on the real data, highest to lowest: `recent_encounters` 0.4543,
  `num_medications` 0.2474, `age` 0.1361, `num_conditions` 0.1308, `gender_encoded` 0.0314.
  Check: `metrics["feature_importance"]` from `train_model`.
- The model features are `age, num_conditions, num_medications, recent_encounters,
  gender_encoded`. Check: `FEATURES` in `src/models/__init__.py`.

## Prediction endpoint

- `POST /api/v1/predict` returns a rule-based score, not the RandomForest output. The score is
  a weighted sum of four threshold checks (recent_encounters, medications, age, conditions).
  Check: the `WEIGHT_*` and `THRESHOLD_*` constants and the scoring block in `src/api/main.py`.
- The trained model supplies the `confidence` value only, derived from its predicted
  probability. Check: `predict_risk(...)` call and the `confidence` line in `src/api/main.py`.
- The rule weights follow the feature-importance order measured on the real data.
  Check: the comment block above `WEIGHT_ENCOUNTERS` in `src/api/main.py`.

## API surface

- The API exposes 14 routes. Check: the `@app` decorators in `src/api/main.py`:
  `GET /`, `GET /health`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me`,
  `POST /api/v1/predict`, `GET /api/v1/institutions`, `POST /api/v1/data/ingest`,
  `GET /api/v1/admin/users`, `POST /api/v1/admin/users`, `DELETE /api/v1/admin/users/{id}`,
  `POST /api/v1/admin/retrain`, `GET /api/v1/admin/retrain/status`, `GET /api/v1/services`,
  `GET /api/v1/model/info`.
- Authentication accepts either an `X-API-Key` header or a `Bearer` JWT.
  Check: `require_auth` in `src/api/main.py`.
- JWTs use HS256 and expire after 8 hours.
  Check: `JWT_ALGO`, `TOKEN_TTL_HOURS` and `_make_token` in `src/api/main.py`.
- There are two in-memory demo users, `admin` and `analyst`, and admin-only routes enforce the
  role. Check: `_USERS` and `require_admin` in `src/api/main.py`.
- `GET /health` reports API liveness only. Dependency reachability is probed by
  `GET /api/v1/services`. Check: both handlers in `src/api/main.py`.
- The institution counts DKFZ 500, UKHD 700, EMBL 300 are hardcoded placeholders, not derived
  from the dataset. Check: the `institutions` handler in `src/api/main.py`.

## Monitoring

- Six custom Prometheus metrics are defined: `http_requests_total`,
  `http_request_duration_seconds`, `active_connections`, `predictions_total`,
  `prediction_duration_seconds`, `model_confidence_score`.
  Check: `src/monitoring/__init__.py`.
- The metrics HTTP server runs on port 8001 by default.
  Check: `start_metrics_server` default and `METRICS_PORT` in `src/api/main.py`.

## FHIR handling

- `validate_fhir_record` checks for the presence of `resourceType`, `id`, `gender`,
  `birthDate`. Check: `FHIR_REQUIRED_FIELDS` in `src/data/__init__.py`.
- `POST /api/v1/data/ingest` accepts records whose `resourceType` equals `Patient` and rejects
  the rest with an error message. Check: the `ingest` handler in `src/api/main.py`.

## Tests

- The suite has 49 tests and all pass: 29 in `test_api.py`, 11 in `test_data.py`, 9 in
  `test_models.py`. Check: `pytest tests/ -q` and `grep -c '^def test_' tests/*.py`.
- Line coverage of `src` is 71 percent. Check: `pytest tests/ --cov=src`.
- `src/pipelines/__init__.py` has no direct test coverage (it needs a running MLflow server).
  Check: the coverage report shows 0 percent for that file.

## Containers and infrastructure

- `docker-compose.yml` defines 8 services: postgres, mlflow, api, prometheus, grafana, minio,
  airflow, frontend. Check: the `services:` block.
- The API Dockerfile uses `python:3.10-slim`, installs from `requirements.txt`, and runs as a
  non-root user `appuser`. Check: `Dockerfile`.
- `k8s/` contains 13 Kubernetes manifests plus a Prometheus scrape config `prometheus.yml`.
  Check: `ls k8s/`.
- `infra/terraform/` contains 13 `.tf` files. They are flat configuration files and define no
  reusable Terraform `module` blocks. Check: `ls infra/terraform/*.tf` and
  `grep -r 'module "' infra/terraform`.
- Two Airflow DAGs exist: `fhir_data_ingestion` (daily) and `model_retraining` (weekly). Both
  operate on synthetic or simulated records, not live institution feeds.
  Check: `airflow/dags/` and the inline comments there.

## Frontend

- The frontend is React with TypeScript, Vite and Tailwind, about 1,851 lines under
  `frontend/src`. Check: `frontend/package.json` and
  `find frontend/src -name '*.ts*' | xargs wc -l`.
- It has 6 pages: Login, Dashboard, Predict, Monitoring, Admin, Institutions.
  Check: `frontend/src/pages/`.

## Tooling

- Black, Flake8 and Mypy all pass on `src`, `tests`, `scripts`, `airflow`.
  Check: the `lint` target in the `Makefile`.
- Dependency versions are pinned in `requirements.txt`.
