# Design Decisions

Each entry records a real choice in the code, the alternative, the reason, and the cost.

## 1. The prediction endpoint serves the model, and the band comes from the model score

Decision: `POST /api/v1/predict` calls `predict_proba` on the loaded model and returns that
probability as `readmission_risk`. It calls `predict` for `predicted_readmission`. The LOW,
MEDIUM and HIGH band is a cut on the same probability at 0.30 and 0.60.

Alternative: keep the earlier weighted-threshold rule, which was stable and explainable.

Reason: the project is described as an ML platform. A rule that never changes when the model is
retrained makes every other part of the system decorative. Serving the model is what makes
retraining, the registry and the audit trail mean something.

Trade-off: the outputs are now only as good as a ROC-AUC 0.6319 model, and they change when the
model changes. That is the honest position. The weakness is stated in `docs/LIMITATIONS.md`
rather than hidden behind a rule.

## 2. Risk bands are fixed cut points, not quantiles of the training distribution

Decision: 0.30 and 0.60, as constants in `src/models/__init__.py`.

Alternative: store quantiles of the training score distribution with the model, so that HIGH
always means the top decile.

Reason: fixed cut points are legible, testable and stable across retrains. Quantile bands would
have to be persisted with the artefact and would then differ between a local pickle and a
registry model.

Trade-off: the cut points are not tied to any operating requirement, and because the classifier
is fitted with balanced class weights they are not probabilities of readmission in the
population.

## 3. The database is required, and it defaults to SQLite

Decision: `DATABASE_URL` selects the backend. It defaults to a local SQLite file so a clean
checkout runs with no services. docker-compose, Kubernetes and CI point it at PostgreSQL, and CI
runs the whole suite against PostgreSQL 15.

Alternative: require PostgreSQL always, or keep the database optional.

Reason: an optional database is a database that is never really used. Making it required moves
users and the audit trail into it for good. Defaulting to SQLite keeps the quick start to three
commands.

Trade-off: two engines are exercised, so anything engine-specific has to be avoided in the
models. CI running against PostgreSQL is what stops that drifting.

## 4. A failed audit write fails the request

Decision: if the prediction row cannot be written, `POST /api/v1/predict` returns 503 and no row
is left behind.

Alternative: return the prediction and log the failure.

Reason: the audit trail is the point. A prediction that was served but not recorded is exactly
the case an audit trail exists to prevent.

Trade-off: the API's availability is now bounded by the database's. That is the correct coupling
for this feature, and `GET /health/ready` reports it.

## 5. No migration tool yet

Decision: tables are created from the SQLAlchemy models with `create_all` at startup.

Alternative: Alembic from the beginning.

Reason: there is one schema, no deployed database and no data to migrate. Alembic would add a
directory of revisions that have never been applied to anything.

Trade-off: the first schema change against a database holding real rows will need Alembic
introduced first, with the current schema as the baseline revision. This is written down here so
it is a decision rather than an oversight.

## 6. bcrypt directly instead of passlib

Decision: `src/auth` calls the `bcrypt` package.

Alternative: `passlib`, which the project previously declared.

Reason: passlib 1.7.4 is from 2020 and breaks against current bcrypt releases. Its
`dummy_verify` raises on modern bcrypt, and its backend detection logs an error on import.
Calling bcrypt directly removes a dead abstraction layer.

Trade-off: no built-in scheme migration. If the hash scheme ever changes, the upgrade-on-login
path has to be written by hand.

## 7. JWT_SECRET is required with no default

Decision: `src/auth` raises at import if `JWT_SECRET` is unset or shorter than 16 characters.

Alternative: a default with a warning.

Reason: a default secret in the source is a signing key that anyone can read. A process that
cannot start is a loud failure. A process that starts with a public key is a silent one.

Trade-off: every entry point has to provide it. `make env` generates one into `.env`,
docker-compose reads that file, and Kubernetes reads it from the Secret.

## 8. The model is logged to MLflow as a pipeline, not as a bare classifier

Decision: `build_inference_pipeline` puts the fitted scaler and the classifier into one
`sklearn.pipeline.Pipeline`, and that is what is logged and registered.

Alternative: log the classifier and keep the scaler beside it.

Reason: a registry artefact has to carry its own preprocessing. Otherwise loading version 3 and
scaling with version 2's statistics is a silent, plausible-looking error.

Trade-off: the local pickle still stores the model and scaler separately for backward
compatibility, so there are two shapes of artefact in the codebase.

## 9. The API can load from the registry, but falls back to a file

Decision: with `MODEL_URI` set, the API loads that version from MLflow. If the registry is
unreachable it logs a warning and loads `MODEL_OUTPUT_PATH`.

Alternative: fail to start without the registry.

Reason: the registry is the right source of truth in a deployment and the wrong dependency for a
local demo. The fallback is visible: `GET /api/v1/model/info` reports `model_source`.

Trade-off: a misconfigured registry degrades quietly to a possibly older artefact. The
`model_source` field and the log line are what make that detectable.

## 10. The processed CSV is a DVC output with cache: false

Decision: `data/raw/diabetes_readmission.csv` and `models/readmission_model.pkl` are cached DVC
outputs and live in the remote. `data/processed/patients.csv` and `metrics/train_metrics.json`
are declared with `cache: false`, so they stay in git.

Alternative: DVC-track everything, or DVC-track nothing.

Reason: the 16 MB raw file and the 8 MB pickle do not belong in git. The 1.8 MB processed CSV
and the metrics JSON do: they are small, readable, diffable, and keeping them in git means a
clone can train and run the tests without pulling from a remote. DVC still tracks their hashes
in `dvc.lock` and still reproduces them.

Trade-off: `dvc pull` does not restore the processed CSV. Git does. That has to be explained,
which is what `docs/data_versioning.md` is for.

## 11. Airflow gets its own image, and does not get DVC

Decision: `airflow/Dockerfile` extends `apache/airflow:2.8.0-python3.11` with scikit-learn and
MLflow pinned to the API's versions. DVC is not installed and the DAGs do not call it.

Alternative: use the stock Airflow image and let the DVC tasks skip silently, which is what the
DAGs used to do.

Reason: the stock image has no scikit-learn, so the training DAG could never have worked in it.
Adding DVC as well drags in a newer fsspec, cryptography and botocore, which breaks several
bundled Airflow providers. Tasks that silently skip are worse than tasks that do not exist.

Trade-off: the Airflow image has to be built rather than pulled, and data versioning is a
repository-level operation rather than a scheduled one.

## 12. RBAC grants the API nothing

Decision: the `healthalliance-api` ServiceAccount has no Role and
`automountServiceAccountToken: false`. The Role and RoleBinding belong to a separate
`healthalliance-deployer` account that the CI job uses.

Alternative: give the API a Role so there is something to point at.

Reason: the API never calls the Kubernetes API. Least privilege for it is nothing at all.
Writing a Role it does not need would be RBAC theatre. The deploy job does call the API, so that
is where a real least-privilege Role belongs, scoped to the verbs the job actually runs.

Trade-off: it is less obviously impressive than a page of rules, and a reviewer has to read the
comment to see why.

## 13. Compose for local, Kubernetes and Terraform for the target

Decision: `docker-compose.yml` runs the whole stack locally. `k8s/` and `infra/terraform/`
describe the intended AWS deployment.

Alternative: only provide local compose, or only provide cloud manifests.

Reason: reviewers can run everything locally, while the infra code shows the intended shape. The
manifests are now validated in CI by kubeconform, so they are known to be well formed.

Trade-off: validated is not deployed. The Terraform is still unexercised.
