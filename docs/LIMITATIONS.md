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
- FHIR validation covers `resourceType`, `id`, `gender` and `birthDate` only. It does not
  validate extensions, contained resources, identifiers, names, addresses or any other element,
  and it is not a conformance check against a StructureDefinition.

## Persistence and state

- Users and the prediction audit trail are in the database. Training status and the loaded
  model are still per process, so with the Dockerfile's 4 Uvicorn workers each worker reports
  its own retrain status.
- `POST /api/v1/admin/retrain` trains inside the API process. That is acceptable for a demo and
  wrong for anything larger. Training belongs in the Airflow DAG, which does it properly.
- There is no schema migration tool. Tables are created from the SQLAlchemy models at startup.
  See `docs/DESIGN_DECISIONS.md` for why, and what would have to change first.
- The audit trail is append only by convention. Nothing in the database enforces it.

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

## Infrastructure

- The Kubernetes manifests are validated against the upstream schemas, and `make kind-smoke`
  applies them to an ephemeral local kind cluster and waits for the workloads to be ready. That
  is a local cluster on one node with one API replica. They have never been applied to EKS or
  to any cloud account, and there is no permanent deployment, no VPN, no live URL and no
  uptime.
- The kind run replaces three things the real manifests cannot use locally: the ECR image
  references, the `gp2` storage class, and the replica counts. Everything else, including the
  RBAC, the HPA, the ServiceMonitor and the Ingress, is applied exactly as it is written.
- The Terraform files have not been applied and are not validated in CI.
- The GDPR and HIPAA documents under `docs/` describe intended handling. They are not an audit
  and no certification exists.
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
5. Apply the Terraform once, to a throwaway account, so the infrastructure moves from
   validated to exercised the way the Kubernetes manifests now have with `make kind-smoke`.
