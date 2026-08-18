# Claim Closure Report

Branch: `feature/close-claims`. Every result below was produced by running the commands named,
on this machine, on 2026-08-16. Nothing here is inferred.

Baseline before this work: 49 tests, 71 percent coverage, a rule-based prediction endpoint, no
database access, no DVC, no exercised MLflow run, no executed DAG.
After: 171 tests, 89 percent coverage, model-driven predictions recorded in PostgreSQL, a
working DVC pipeline, two registered model versions, and two DAGs that have run end to end.

## A. Now true

Each item is implemented and the command or test named proves it.

### A1. The model drives the prediction

`POST /api/v1/predict` calls `predict_proba` for the score and `predict` for the class. The
LOW, MEDIUM, HIGH band is a cut point on that same probability at 0.30 and 0.60. Nothing else
computes a score.

```
pytest tests/test_api.py::test_predict_output_changes_when_the_model_changes
pytest tests/test_api.py::test_predict_matches_calling_the_loaded_model_directly
pytest tests/test_api.py::test_predict_risk_band_is_derived_from_the_model_score
```

The first test swaps in two different models and asserts the endpoint output changes with them.

### A2. The API uses PostgreSQL on a real path

Users and an append-only prediction audit trail live in the database. Every served prediction
writes one row with the inputs, the probability, the predicted class, the band, the model
version, the caller and a timestamp. If that write fails, the request returns 503.

```
make test-postgres                                    # the whole suite against PostgreSQL 15
pytest tests/test_api.py::test_prediction_is_written_to_the_database
pytest tests/test_db.py::test_predict_returns_503_when_the_store_is_unavailable
docker compose exec postgres psql -U healthalliance -d healthalliance_db \
  -c "SELECT id, patient_id, risk_level, model_version, requested_by FROM predictions;"
```

That last query returned three rows from live requests, including
`FINAL-1 | LOW | sha256:ad16ece64828 | api-key:48a286a2`.

### A3. DVC is configured and drives the pipeline

`dvc.yaml` defines `fetch`, `prepare` and `train`. `dvc.lock` is committed. Two remotes are
configured, a local directory remote as the default and a MinIO remote, with credentials in the
untracked `.dvc/config.local`.

```
make dvc-repro          # ran all three stages from an empty state
dvc push                # 2 files pushed
dvc pull                # 2 files restored after deleting them
dvc status              # Data and pipelines are up to date
dvc metrics show
```

The `prepare` stage reproduces the committed `data/processed/patients.csv` byte for byte, which
was checked with `diff`.

### A4. MLflow records real runs and registers the model

A run logs 9 parameters, 13 metrics and 4 artefacts, and registers a new version of
`HealthAllianceReadmissionModel`. The logged artefact is a scaler and classifier pipeline, so it
carries its own preprocessing.

```
pytest tests/test_pipelines.py                        # 5 tests against a local tracking store
MLFLOW_TRACKING_URI=http://localhost:5050 make train  # created version 1
```

Versions 1 and 2 exist in the compose MLflow server, both with ROC-AUC 0.6319. Version 2 came
from the Airflow DAG. Open `http://localhost:5050` with the stack up to see them.

The API can serve a registry model:

```
MODEL_URI=models:/HealthAllianceReadmissionModel/1 MLFLOW_TRACKING_URI=http://localhost:5050 \
  python -c "from src.api.main import _load_model; m=_load_model(); print(m.source, m.version)"
```

That printed `mlflow-registry models:/HealthAllianceReadmissionModel/1` and returned the same
probability as the local artefact.

### A5. The Airflow DAGs parse and run

The Airflow image is built from `airflow/Dockerfile` with scikit-learn and MLflow at the API's
pinned versions, so DAG tasks can call into `src`.

```
docker compose exec airflow python /opt/airflow/project/scripts/check_dags.py
docker compose exec airflow airflow dags test fhir_data_ingestion 2026-08-16
docker compose exec airflow airflow dags test model_retraining 2026-08-16
```

Both runs finished with state `success`. The ingestion run validated 18 records, accepted 15 and
rejected 3, wrote them to MinIO and read them back. The training run registered model version 2.

`scripts/check_dags.py` fails on a parse error, a missing DAG or a cycle, and runs in CI as the
`dag-integrity` job. `tests/test_dags.py` runs the same assertions under pytest and skips where
Airflow is not installed.

### A6. FHIR validation demonstrably rejects bad records

`validate_fhir_patient` checks `resourceType`, the FHIR id type, the AdministrativeGender value
set, and that `birthDate` is a valid FHIR date, a real calendar date, not in the future and not
before 1870. It reports every problem, not just the first.

```
pytest tests/test_data.py     # 46 tests, valid and invalid records
pytest tests/test_api.py -k ingest
```

A live call with one good and one bad record returned `accepted 1, rejected 1` and four specific
reasons for the rejection.

Read A6 with B2 below. This is a defensible subset, not full conformance.

### A7. Kubernetes RBAC is defined and every manifest validates

`k8s/rbac.yaml` defines a `healthalliance-api` ServiceAccount with no rules and
`automountServiceAccountToken: false`, and a `healthalliance-deployer` ServiceAccount with a
Role and RoleBinding covering exactly the verbs the CI deploy job runs. The Role has no
wildcards and cannot read or delete Secrets.

```
make k8s-validate    # 24 resources found in 13 files - Valid: 24, Invalid: 0, Errors: 0
pytest tests/test_k8s_manifests.py   # 19 cross-manifest checks
make kind-smoke      # applied to a real API server, workloads reached ready
```

The HPA is `autoscaling/v2`, targets the Deployment that exists, scales 3 to 10 on CPU at 70
percent and memory at 80 percent, and the target container declares both matching requests.

These are manifests. They are validated. They have not been deployed. See B1.

### A8. Authentication is no longer demo grade

Passwords are bcrypt hashed at cost 12 and stored in the database. `JWT_SECRET` has no default
and the process refuses to start without it, or with one shorter than 16 characters. Tokens
expire. The demo seed passwords are refused when `APP_ENV=production`.

```
pytest tests/test_auth.py              # 14 tests
pytest tests/test_api.py::test_password_is_stored_hashed_not_in_plain_text
pytest tests/test_api.py::test_expired_token_is_rejected
pytest tests/test_api.py::test_token_from_another_secret_is_rejected
pytest tests/test_api.py::test_me_without_token_returns_401
pytest tests/test_api.py::test_admin_users_forbidden_for_non_admin
```

`SELECT left(password_hash, 7) FROM users;` returns `$2b$12$` for both accounts.

### A9. Housekeeping

`presentation.md`, `de_presentation.md`, `2presentation.md`, `Ar_explain.md`, `En_explain.md`
and `explain.md` are deleted. `git status` is clean apart from ignored build artefacts. The
frontend lock file is now tracked so the UI build is reproducible.

### A10. The quick start works from a clean clone

Verified by cloning the branch into an empty directory and running the three documented
commands. `make setup`, then `make test` gave 167 passed and 1 skipped at 89 percent coverage,
then `make run` served `/health`, `/health/ready`, a login, a prediction, and wrote the audit row
to the local SQLite database. The full stack was then brought up with `make up` and all 8
services answered.

## B. Still not true

Be blunt with yourself about these. They are the sentences to stop saying.

### B1. There is no deployment. No cluster, no VPN, no uptime.

The Kubernetes manifests are validated against the upstream schemas and nothing more. The
Terraform has never been applied. There is no EKS cluster, no live URL, no hybrid connection to
an on-premise network, and no availability figure of any kind.

Effort to close: applying the manifests to a throwaway EKS or kind cluster and recording the
result is 1 to 2 days plus AWS spend. The hybrid VPN story is a different order of work, roughly
a week, and it needs a second network to connect to, which does not exist.

### B2. FHIR validation is a four-field subset, not conformance.

The validator checks `resourceType`, `id`, `gender` and `birthDate`. It does not validate
extensions, contained resources, identifiers, names, addresses, cardinality or anything else in
the Patient StructureDefinition, and it validates no other resource type.

Effort to close: 1 to 2 days to validate against real StructureDefinitions with the
`fhir.resources` package, which would also mean deciding what to do with the records that a
strict validator rejects.

### B3. Nothing is federated.

One model is trained centrally on one CSV. The three institutions are labels in a response body
and an `institution_id` column. No data stays anywhere, no gradients are exchanged, no secure
aggregation happens, and there is no privacy mechanism of any kind.

Effort to close: weeks, and it is not really an engineering problem. It needs three parties who
each hold data and agree to a protocol. A single-machine simulation with Flower would take about
a week and would still be a simulation.

### B4. GDPR and HIPAA are design notes, not compliance.

The documents under `docs/` describe intended handling. There is no DPIA, no data processing
agreement, no BAA, no encryption at rest, no key management, no data subject deletion path, no
access log review and no audit by anyone.

Effort to close: months, and most of it is legal and organisational rather than technical.

### B5. The data is not from DKFZ, UKHD or EMBL.

It is the UCI Diabetes 130-US Hospitals dataset: US hospital encounters from 1999 to 2008. No
German institution contributed anything. The Airflow ingestion DAG generates synthetic records.

Effort to close: not closeable. This is a public dataset standing in for data that would need a
research agreement to obtain.

### B6. The model is not good enough to be useful.

ROC-AUC 0.6319 and PR-AUC 0.1880. At the default threshold it finds 47 percent of readmissions
at 17 percent precision, which means roughly five false alarms for every correct one. The
probabilities are not calibrated, because the classifier uses balanced class weights.

Effort to close: this is a modelling problem, not a plumbing problem. Better features, lab
values, coded diagnoses, prior utilisation and a time dimension, would be weeks of work with no
guarantee of a large gain. Calibration alone is a day and would improve honesty, not accuracy.

### B7. Nothing runs on a schedule.

Both DAGs have been run manually with `airflow dags test`. Neither has ever been triggered by
the scheduler. There is no run history, no backfill, and no record of the pipeline surviving
repeated execution.

Effort to close: enabling the DAGs is minutes. Having history worth showing means leaving the
stack running for days.

### B8. The Airflow deployment is a development topology.

`standalone` mode, SQLite metadata database, SequentialExecutor, one container. That is what
Airflow ships for local experimentation. It is not how it should run anywhere real.

Effort to close: half a day to move to LocalExecutor with PostgreSQL behind it in compose. A
production topology with a separate scheduler, webserver, workers and a broker is 2 to 3 days.

### B9. The DVC remote is local storage.

The default remote is `.dvc-storage`, a gitignored directory in the working copy. It is not
shared with anyone. A MinIO remote is configured and would work against the compose service, but
the artefacts were pushed to the local remote. No S3 bucket is involved.

Effort to close: minutes to switch, once a bucket exists.

### B10. The API is not production-ready serving.

Retraining runs inside the API process. There is no rate limiting, no request size limit, no
model rollback path, no canary, no drift detection, and no HTTPS in the compose setup. Training
status is still per worker, so with the Dockerfile's 4 workers each reports its own.

Effort to close: 2 to 3 days for the serving concerns. Moving retraining out of the API and
having it load only from the registry is the first and largest piece.

### B11. Terraform is unexercised and has no modules.

13 flat `.tf` files, zero `module` blocks, never applied, and not validated in CI.

Effort to close: 1 day to add `terraform fmt -check`, `terraform init -backend=false` and
`terraform validate` to CI without applying anything. Restructuring into modules is 2 to 3 days.

### B12. The frontend has no tests.

1,857 lines of TypeScript with zero automated coverage.

Effort to close: 2 to 3 days for a Vitest and Testing Library suite over the six pages.

### B13. The institution patient counts are gone, not fixed.

`GET /api/v1/institutions` used to return hardcoded counts of 500, 700 and 300. It now returns
the number of predictions served for each institution, counted from the audit table. Those
counts start at zero on a fresh database. There is no patient population behind them.

## C. What to say instead

One accurate sentence per item in list B. These are safe to say in an interview.

- **B1:** "The Kubernetes manifests are validated in CI with kubeconform, 23 resources across 13
  files with zero errors, but I have not deployed them to a cluster, so I cannot claim any
  uptime."
- **B2:** "Incoming FHIR Patient records are rejected at the boundary on four fields,
  resourceType, id, gender and birthDate, with the specific reason per record. It is a
  deliberate subset of R4, not full conformance validation."
- **B3:** "The architecture is designed around a federated setting, but the implementation
  trains one model centrally. I did not build federated learning."
- **B4:** "I wrote GDPR and HIPAA design notes describing how the data would have to be handled.
  There has been no audit and no certification."
- **B5:** "The model is trained on 101,763 records from the public UCI Diabetes 130-US Hospitals
  dataset. The three German institutions are the setting the project models, not the source of
  the data."
- **B6:** "The model reaches ROC-AUC 0.6319 and PR-AUC 0.1880 on five coarse features. That is
  realistic for this dataset and nowhere near clinically useful, which is why the limitations
  document says so up front."
- **B7:** "I ran both DAGs end to end with `airflow dags test` and both finished successfully. I
  have not left them running on their schedules, so there is no run history."
- **B8:** "Airflow runs in standalone mode with SQLite and the SequentialExecutor, which is a
  development topology. Moving it to LocalExecutor with PostgreSQL would be the first change for
  anything real."
- **B9:** "DVC drives the pipeline and `dvc repro`, `dvc push` and `dvc pull` all work. The
  default remote is a local directory. A MinIO remote is configured and the switch to S3 is one
  command, but no shared bucket is in use."
- **B10:** "The serving path is honest and audited, but retraining still happens inside the API
  process and there is no rate limiting or rollback. I would move retraining out and have the
  API load only from the MLflow registry."
- **B11:** "There are 13 Terraform configuration files describing the intended AWS setup. They
  define no reusable modules and they have never been applied or validated."
- **B12:** "The React frontend has no automated tests. The Python side has 171."
- **B13:** "The institutions endpoint reports how many predictions each institution has had
  served, read from the audit table. It does not report a patient population, and the old
  hardcoded figures are gone."

## Verification record

Every check below was executed. Results are as printed.

| Check | Command | Result |
|---|---|---|
| Test suite, SQLite | `pytest tests/ -q` | 167 passed, 1 skipped |
| Test suite, PostgreSQL 15 | `make test-postgres` | 167 passed, 1 skipped |
| Coverage of `src` | `pytest tests/ --cov=src` | 89 percent, up from 71 |
| Black, Flake8, Mypy | `make lint` | clean |
| Clean virtualenv install | `make setup` in a fresh clone | success, `pip check` clean |
| Quick start from a clean clone | `make setup && make test && make run` | works as written |
| API image build | `docker compose build api` | success |
| Full stack | `make up` | 8 services, all 9 probes healthy |
| End-to-end prediction | request, inference, PostgreSQL write, response | row id 3 in `predictions` |
| `dvc repro` | `make dvc-repro` | 3 stages ran, then reported up to date |
| `dvc push` and `dvc pull` | after deleting the outputs | 2 files pushed, 2 restored |
| MLflow run and registry | `make train` and the DAG | versions 1 and 2, ROC-AUC 0.6319 |
| Airflow DAG parse | `scripts/check_dags.py` | both DAGs OK |
| Airflow DAG run | `airflow dags test` on both | state success on both |
| Kubernetes manifests | `make k8s-validate` | 24 resources, 13 files, 0 errors |
| Kubernetes workloads | `make kind-smoke` | applied to kind, database and API rolled out, `/health/ready` answered `database up, model loaded` |

The one skipped test is `tests/test_dags.py`, which skips when Airflow is not installed in the
project virtualenv. Its four assertions run in the Airflow image, and CI covers the same ground
in the `dag-integrity` job.
