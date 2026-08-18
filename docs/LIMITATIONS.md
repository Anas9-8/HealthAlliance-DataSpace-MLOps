# Limitations and Known Issues

An honest list of what the project does not do and where it is simplified. It is written so a
reviewer does not have to discover these by reading the code. Numbers trace to
`docs/VERIFIED_FACTS.md`.

## Modelling

- The model is weak. ROC-AUC is 0.6319 and PR-AUC is 0.1880 on real data with five coarse
  features. At the default decision threshold it recalls 47 percent of readmissions at 17
  percent precision. That is realistic for 30-day readmission from these five features. It is
  nowhere near good enough for clinical use.
- The predicted probabilities are not calibrated. The classifier is fitted with
  `class_weight="balanced"`, so its scores are shifted away from the 11.16 percent base rate.
  A score of 0.60 does not mean a 60 percent chance of readmission.
- The LOW, MEDIUM and HIGH cut points at 0.30 and 0.60 are chosen, not derived from an
  operating requirement. There is no cost model behind them.
- There is no cross-validation, no hyperparameter search and no drift detection.
- Feature engineering is minimal. Diagnoses are counted, not coded. There is no time dimension.

## Data

- The dataset is US hospital data from 1999 to 2008. The project is framed around three German
  institutions. The data is a stand-in, not their data.
- No real institution feed exists. The ingestion DAG generates synthetic FHIR records.
- FHIR validation checks the base R4B `Patient` StructureDefinition, the AdministrativeGender
  binding and a local ingestion profile. It does not consult a terminology server for any other
  binding, apply any profile beyond the base definition, resolve Bundles or references, or
  evaluate FHIRPath invariants. Only Patient is validated; no other resource type is accepted.

## Persistence and state

- Users and the prediction audit trail are in the database. Training status and the loaded
  model are still per process, so with the Dockerfile's 4 Uvicorn workers each worker reports
  its own retrain status.
- `POST /api/v1/admin/retrain` trains inside the API process. That is acceptable for a demo and
  wrong for anything larger. Training belongs in the Airflow DAG, which does it properly.
- There is no schema migration tool. Tables are created from the SQLAlchemy models at startup.
  See `docs/DESIGN_DECISIONS.md` for why, and what would have to change first.
- The audit trail is append only by convention. Nothing in the database enforces it.

## Ingestion

- The ingestion index records that a resource arrived and where its payload is. It does not
  store the payload, and nothing reads the index back into the model pipeline yet.
- Repeated ingestion of the same resource creates another row. The table is an append-only log
  of ingestion events, not a deduplicated patient master index.
- The Airflow DAG reflects the `ingested_records` table rather than declaring it, because the
  Airflow image ships SQLAlchemy 1.4 and the API declares the schema with SQLAlchemy 2 models.
  The API, or `scripts/init_db.py`, must have created the schema first.

## Data versioning

- The default DVC remote is a local directory, `.dvc-storage`, which is machine local and not
  committed. Cloning the repository on another machine gives an empty remote until you point
  DVC at MinIO or S3. See `docs/data_versioning.md`.
- The `fetch` stage downloads from the UCI archive, so `dvc repro` from a clean state needs
  network access.
- `data/processed/patients.csv` is a DVC output with `cache: false`, so `dvc pull` does not
  restore it. Git does.

## Pipelines

- The Airflow deployment is `standalone` with a SQLite backend and the SequentialExecutor. That
  is a development topology. It is not how Airflow should run anywhere real.
- The DAGs have been run manually with `airflow dags test`. Nothing has run on its schedule
  over time, so there is no run history to point at beyond those runs.
- DVC is deliberately not installed in the Airflow image and the DAGs do not call it. Data
  versioning happens at the repository level with `dvc repro`.

## Monitoring

- Prometheus scrapes one target, the API metrics endpoint. The database and MLflow are not
  scraped, because neither exposes a Prometheus endpoint without an extra component:
  postgres_exporter for the database, `--expose-prometheus` for MLflow. Four alert rules that
  query those series are kept in the rules file but disabled.
- The Grafana dashboard JSON is imported by hand. Nothing provisions it automatically, so a
  fresh Grafana starts empty.
- No Alertmanager is deployed, so the alert rules evaluate but nothing is delivered anywhere.

## Infrastructure

- The Kubernetes manifests are validated against the upstream schemas and applied to an
  ephemeral kind cluster in CI, where the database and API Deployments must reach a ready
  state. They have never been applied to a persistent or cloud cluster. There is no deployment,
  no VPN, no live URL and no uptime.
- The kind run uses one node, so it exercises scheduling and readiness, not scaling. The HPA
  object is applied and accepted, but no scaling event is triggered and no metrics-server is
  installed, so the autoscaler never actually scales anything in CI.
- The Terraform is formatted, valid and tflint clean in CI. It has never been applied, and no
  plan has been run against real infrastructure, because the AWS provider authenticates before
  it can refresh.
- The GDPR and HIPAA documents under `docs/` describe intended handling. They are not an audit
  and no certification exists. Each section now says which parts are implemented and which are
  policy: the audit trail is real and in PostgreSQL, the retention periods are not enforced by
  any code, and nothing ships logs to CloudWatch.
- The Dockerfile base image is not pinned to a digest.

## Security

- The demo credentials `admin` and `analyst` are still seeded by default in development. They
  are refused when `APP_ENV=production`, but a deployment that forgets to set `APP_ENV` will
  get them.
- API keys are compared against a list from the environment. There is no key rotation, no
  per-key scope and no rate limiting.
- There is no HTTPS termination in the compose setup, no audit log of authentication events,
  and no account lockout after repeated failures.

## Presentation and scope

- The exploratory notebook uses the synthetic generator and needs `matplotlib` and `seaborn`,
  which arrive transitively and are not declared.
- The frontend has no automated tests.
- `dvc` had to be moved from 3.30.0 to 3.67.1 because 3.30.0 no longer runs against current
  releases of its own dependencies. `botocore` is pinned to keep `dvc-s3` and `boto3` in
  agreement.

## What I would build next, and why

1. Calibrate the model, or replace the five features with something that can actually
   discriminate. The serving path is now honest, so the next gain has to come from modelling.
2. Move retraining out of the API process entirely and have the API load only from the MLflow
   registry, with the registry as the single source of truth for what is being served.
3. Add Alembic once there is a database that outlives a `create_all`, and treat the schema as
   an artefact.
4. Run Airflow on a real executor with PostgreSQL behind it, and let the DAGs run on schedule
   long enough to have history.
5. Run `terraform plan` against a real account once, so the infrastructure moves from valid to
   known-correct. Validation catches syntax and references; only a plan catches a bad AMI
   filter or an IAM policy that will not attach.
