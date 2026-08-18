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

## 14. FHIR validation is layered, and each layer says which one it is

Decision: structural conformance comes from the `fhir.resources` R4B models, generated from the
published StructureDefinitions. Two spec rules the generated models do not enforce are added on
top. A local ingestion profile is a third layer, and its errors are prefixed `profile:`.

Alternative: keep the four-field check, or present the whole thing as "FHIR validation".

Reason: R4B `Patient` has no required elements, so a bare `{"resourceType": "Patient"}` is
perfectly conformant and useless to this project. Conflating the specification with what this
project needs would have made both claims vague. Separating them means the error message tells
you whether FHIR rejected your record or HealthAlliance did.

Trade-off: three layers to understand instead of one function. The generated models also cost
about 20 seconds to build, which is why they load on first use rather than at import.

## 15. MinIO holds the payloads, PostgreSQL holds the index

Decision: the ingestion DAG writes the FHIR payload to the object store and one structured row
per accepted record to PostgreSQL, carrying the object key.

Alternative: put the payloads in PostgreSQL as JSONB, or leave the object store as the only
record of what arrived.

Reason: object stores are the right home for immutable documents and the wrong home for
queries. "How many records did UKHD send last week" should not require listing a bucket. The
row makes ingestion history queryable and the object key keeps it traceable to the bytes.

Trade-off: two stores to keep consistent. The DAG writes the object first and the row second,
so a crash between them leaves an object with no row, which is the safer direction.

## 16. The Airflow DAG reflects the ingestion table rather than declaring it

Decision: the DAG reads the table definition from the database with SQLAlchemy reflection.

Alternative: import the SQLAlchemy models from `src.db`, or redeclare the table in the DAG.

Reason: Airflow 2.8 pins SQLAlchemy below 2.0, and `src.db` uses the 2.0 declarative API, so
the models cannot be imported there. Redeclaring the table would create a second definition
that drifts. Reflection keeps one owner for the schema, which is the API.

Trade-off: the DAG needs the schema to already exist. It fails with a message naming
`scripts/init_db.py` when it does not, and compose orders the API before Airflow.

## 17. The manifests are applied to a throwaway cluster, not just schema checked

Decision: `scripts/kind_smoke.sh` creates a kind cluster, applies every manifest, waits for the
database and API to become ready, asserts the RBAC and autoscaler objects exist, and deletes the
cluster. CI runs it on every push.

Alternative: keep kubeconform alone, which validates each document against its schema.

Reason: a schema check cannot see a namespace that no manifest creates, a hostname the API
server rejects, or a memory limit too small for the image it points at. All three were present
and all three were found the first time the manifests met a real API server.

Trade-off: the job is slow, a few minutes, because it builds and side loads a large image. One
node also means it proves readiness rather than scaling, and the overlay has to change five
things for a single-node cluster. Each of those five is listed in the overlay.

## 18. API pod resources are sized from a measurement

Decision: request 512Mi and 250m CPU, limit 1Gi and 1000m, with a startup probe allowing 150
seconds.

Alternative: keep the round numbers that were there, 256Mi request and 512Mi limit.

Reason: those numbers were never checked against the image. The image runs 4 Uvicorn workers,
each worker holds its own scikit-learn and pandas import graph and its own copy of the
RandomForest, and one measures 174 MiB resident. Four of those never fit 512Mi. The cgroup OOM
killer took the workers down during startup and the pod never became ready.

Trade-off: the pod now asks for twice the memory it used to, which is the honest cost of the
worker count the image ships with. Running fewer workers would be the other way to close it.
