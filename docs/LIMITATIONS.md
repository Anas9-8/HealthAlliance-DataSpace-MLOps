# Limitations and Known Issues

This is an honest list of what the project does not do and where it is simplified. It is written
so a reviewer does not have to discover these by reading the code.

## Modelling

- The prediction endpoint is rule-based. It does not return the RandomForest probability. The
  model only produces the `confidence` field. See `docs/DESIGN_DECISIONS.md`.
- Model performance is modest. ROC-AUC is 0.63 on real data with five coarse features. This is
  realistic for 30-day readmission but not strong enough for clinical use.
- There is no probability calibration and no evaluation beyond ROC-AUC. No PR-AUC, no confusion
  matrix at a chosen threshold, no cross-validation.

## State and persistence

- Users, sessions and training status live in memory. They reset on restart.
- The state is not shared across workers. The Dockerfile runs four Uvicorn workers, so each
  worker has its own user list and its own model. The docker-compose command runs a single
  worker, so this only bites in the container image as written.
- Passwords are compared in plain text. `passlib` and `bcrypt` are installed but not used.
- Demo credentials (`admin`/`admin123`, `analyst`/`analyst123`) and the default `JWT_SECRET`
  are in the source. They must be overridden by environment variables before any real exposure.

## Data layer

- The API does not connect to a database. `DATABASE_URL` is defined and a PostgreSQL service
  runs in compose, but no code in `src` opens a connection. `sqlalchemy` and `psycopg2` are
  present largely because MLflow and the intended DB layer depend on them.
- DVC is referenced in the README, the `.gitignore` and the Airflow DAGs, but it is not
  configured. There is no `.dvc` directory and no file is DVC-tracked. The DAG calls to
  `dvc push` and `dvc pull` are guarded and skip silently when DVC is absent.

## Pipelines and infrastructure

- The Airflow DAGs operate on synthetic or simulated records, not live institution feeds. They
  are not scheduled or run as part of this repository.
- The Kubernetes manifests and Terraform files are not applied or validated in CI. There is no
  real AWS deployment, no VPN, and no uptime to report. Treat them as intended design.
- The GDPR and HIPAA documents under `docs/` describe intended handling. They are not an audit
  and no certification exists.

## Declared but unused dependencies

- `bentoml`, `fhir.resources`, `fhirclient` and `kubernetes` were listed in `requirements.txt`
  but are not imported anywhere. They have been removed during the audit to shrink the install.

## Presentation and scope

- The institution patient counts (DKFZ 500, UKHD 700, EMBL 300) are hardcoded placeholders in
  the API. They are not derived from the dataset.
- The exploratory notebook uses the synthetic generator and needs `matplotlib` and `seaborn`,
  which are pulled in transitively but are not part of the core intent.
- The frontend has no automated tests.

## What I would build next, and why

1. Wire the model into the prediction path, or replace it with a stronger, calibrated model, and
   add proper evaluation. Right now the headline "ML platform" serves a rule, which is the single
   biggest gap between the claim and the code.
2. Move users and sessions into PostgreSQL and hash passwords. This turns the demo auth into
   something defensible and makes multi-worker deployment correct.
3. Make the API actually use the database and make `GET /health` verify its dependencies, so the
   health signal means something.
4. Either configure DVC properly or drop the claim, so the data-versioning story matches reality.
5. Validate the infrastructure in CI: lint and `kubeconform` the manifests, and run
   `terraform validate` and `plan`, so the cloud code is known to be correct.
