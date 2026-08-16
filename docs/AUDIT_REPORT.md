# Engineering Audit Report

This document is a historical record of the audit and hardening pass on branch
`audit/hardening`. It describes the repository as it was at that point.

A later pass on branch `feature/close-claims` implemented most of what this report listed as
unchanged or weak. Read `docs/CLAIM_CLOSURE_REPORT.md` for what changed and what did not, and
`docs/VERIFIED_FACTS.md` for the current numbers. In particular, the sections below headed
"Found but deliberately not changed" and "The three weakest remaining aspects" are out of date:
the prediction endpoint now serves the model, the API now uses PostgreSQL, DVC is configured,
and passwords are hashed.

This document records a full audit and hardening pass on the repository. It was produced on
branch `audit/hardening`. Git history was not rewritten.

Every number below was produced by running the code, not by copying a prior claim.

## Phase 1 - Baseline (before any change)

Environment: Python 3.11.9 (the repository documents 3.10; see corrections). Dependencies were
installed into a fresh virtual environment from `requirements.txt`.

| Item | Result |
|---|---|
| Dependency install (`pip install -r requirements.txt`) | Success, exit 0 |
| Test suite (`pytest tests/`) | 37 passed, 0 failed |
| Coverage (`--cov=src`) | 63 percent total |
| Black (`black --check src/ tests/`) | 8 of 10 files would be reformatted |
| Flake8 (`--max-line-length=100`) | 75 findings |
| Mypy (`mypy src/ --ignore-missing-imports`) | 1 error (missing `types-requests` stub) |
| Docker image build | See Phase 10 |
| App start (`uvicorn src.api.main:app`) | Starts, trains on real data at startup, `/health` and `/api/v1/predict` respond |

Baseline code metrics:

| Metric | Value |
|---|---|
| Tracked files (excluding `frontend/node_modules`) | 105 |
| Python lines of code (`src`, `tests`, `scripts`, `airflow`) | 1184 |
| Frontend TypeScript lines of code (`frontend/src`) | 1851 |

Per-file Python line counts at baseline:

```
  0 src/__init__.py
  0 src/api/__init__.py
 32 src/monitoring/__init__.py
 40 src/pipelines/__init__.py
 50 src/models/__init__.py
 55 src/data/__init__.py
 68 scripts/train.py
 73 scripts/prepare_data.py
 76 tests/test_data.py
 77 tests/test_models.py
 87 airflow/dags/training_pipeline_dag.py
105 airflow/dags/data_ingestion_dag.py
125 tests/test_api.py
396 src/api/main.py
```

Verified facts confirmed by running code at baseline:

- `data/processed/patients.csv` has 101,763 data rows (verified with `wc -l` minus header).
- Training on that file gives ROC-AUC 0.6319, which rounds to 0.63.
- Feature importance order from the trained model: `recent_encounters` 0.4543, `num_medications`
  0.2474, `age` 0.1361, `num_conditions` 0.1308, `gender_encoded` 0.0314. This matches the
  ordering written in the `src/api/main.py` scoring comment.
- The test suite contains exactly 37 tests (19 in `test_api.py`, 11 in `test_data.py`, 7 in
  `test_models.py`).

## Before and after

| Metric | Before | After |
|---|---|---|
| Tests passing | 37 | 49 |
| Coverage of `src` | 63 percent | 71 percent |
| Black | 8 of 10 files need reformatting | clean |
| Flake8 | 75 findings | 0 |
| Mypy | 1 error | 0 |
| Tracked files (excl node_modules) | 105 | 115 |
| Python lines of code | 1184 | 1670 |
| CI lint | decorative (`continue-on-error`) | gates the build |
| Dependencies declared but unused | 4 heavy packages | removed |

The line count rose because tests, docstrings, config and new documentation were added, not
because logic grew.

## Phase 2 - Truth audit

Verified claims with pointers are in `docs/VERIFIED_FACTS.md`. The numbers that hold up:
101,763 rows, ROC-AUC 0.63, the feature-importance order, the original 37 tests, 6 metrics, and
the endpoint list. Claims that did not hold are in "Claims corrected or removed" below.

## Phase 3 - Removals

- Deleted the `sys.path` and unused `pytest` and `load_patient_data` imports from the test files;
  path setup moved to `tests/conftest.py`.
- Removed the unused `numpy` import from `src/models`.
- Removed four declared but never imported dependencies from `requirements.txt`: `bentoml`,
  `fhir.resources`, `fhirclient`, `kubernetes`. A clean reinstall, the full test suite and all
  linters still pass without them.
- Removed the redundant `pip install pytest pytest-cov` step in the CI test job, since they are in
  `requirements.txt`.
- Nothing improper was tracked in git (no `.pkl`, no `__pycache__`, no venvs). The model binary
  and caches were already gitignored.

## Phase 4 - Code quality

- Added type hints and short docstrings to public functions across `src`.
- Introduced named constants for the scoring weights and thresholds, the JWT TTL, the model
  hyperparameters and the feature and FHIR field lists, replacing magic numbers.
- Made the prediction scoring comment accurate: it now states plainly that the score is
  rule-based and that the model supplies confidence only.
- Made `GET /health` honest. It no longer claims the database and MLflow are connected. It
  reports API liveness, and `GET /api/v1/services` does the real dependency probing.
- Replaced two broad `except Exception` blocks in the API with specific exceptions
  (`http_requests.RequestException`, `OSError`), and gave the retrain background thread a logged,
  narrowed handler.
- Replaced deprecated `datetime.utcnow()` with timezone-aware calls.
- Eliminated the scikit-learn "X does not have valid feature names" warning by aligning inference
  columns with the fitted scaler.
- Formatted the whole codebase with Black at a 100-character line length and made Flake8 agree via
  `.flake8`, so the toolchain is internally consistent.

Two real bugs were fixed here:

- `scripts/prepare_data.py` called `.astype(int)` on the whole frame including the text `gender`
  column, which would raise. It now casts only the numeric columns, so the script can actually
  reproduce the committed CSV.
- `scripts/train.py` assumed `conditions` and `medications` string columns that the processed CSV
  does not have, so `--data data/processed/patients.csv` would raise `KeyError`. It now handles
  both the processed numeric format and the raw list format.

## Phase 5 - Tests

- Added 12 tests covering paths that had no coverage: JWT login success and failure, missing and
  invalid tokens, JWT-authenticated prediction, admin role enforcement, invalid-role rejection,
  empty ingest, model-info, and the two new training validation errors.
- All tests are deterministic. They use fixed seeds and the in-process `TestClient`, with no
  network, clock or ordering dependence.
- Coverage of `src` rose from 63 to 71 percent. The untested part is `src/pipelines`, which needs
  a live MLflow server; this is stated in `docs/VERIFIED_FACTS.md`.

## Phase 6 - Security

- Searched the working tree. No real secrets, keys or tokens are present. The only credentials in
  source are demo values (`admin123`, `analyst123`) and placeholder passwords in compose and k8s
  that already say "change in production".
- Rewrote `.env.example` so it lists exactly the variables the API reads, with descriptions and no
  real values. The stale `API_SECRET_KEY` and `API_ALGORITHM` entries, which the code never reads,
  were removed.
- Added a `.dockerignore`. The image previously copied `node_modules`, the virtualenvs and `.git`
  into a layer because `Dockerfile` uses `COPY . .`. The build context and image are now minimal.
- Confirmed the container runs as the non-root `appuser`.
- Created `scripts/create_k8s_secrets.sh`, which the CI deploy step and `k8s/secrets-template.yaml`
  referenced but which did not exist. It builds the secret from environment variables or AWS SSM.

No value needs rotation, because none was ever a live secret.

## Phase 7 - Reproducibility

- Added a `Makefile` with `setup`, `test`, `lint`, `format`, `run`, `up`, `down`, `data` and
  `clean` targets.
- Made CI genuinely gate. `code-quality.yaml` previously ran Black, Flake8 and Mypy with
  `continue-on-error: true`, so it never failed. It now fails on any finding and also checks
  `scripts` and `airflow`.
- Added `pyproject.toml` and `.flake8` so Black and Flake8 share a 100-character line length.
- Dependencies remain fully pinned. A clean virtualenv install from `requirements.txt` was
  verified, followed by a clean run of the test suite and all linters.
- Verified the quick-start path end to end: `make setup`, `make test` (49 passing), `make lint`
  (clean), `make run` plus a health and predict call.

## Phase 8 - Engineering rationale

See `docs/DESIGN_DECISIONS.md` (8 entries) and `docs/LIMITATIONS.md`.

## Phase 9 - README

The README was rewritten from scratch. It drops the marketing language, the emoji-style badge
wall and the unverified figures. It now states the problem plainly, gives a verified three-command
quick start, lists only checked facts, and links to the design and limitations documents. Every
number in it traces to `docs/VERIFIED_FACTS.md`.

## Phase 10 - Final verification

| Check | Result |
|---|---|
| Full test suite | 49 passed, 0 failed |
| Black | clean |
| Flake8 | clean |
| Mypy | clean |
| Clean virtualenv install from `requirements.txt` | success |
| Docker image build with `.dockerignore` | success |
| Container run, `/health` and `/api/v1/predict` | both respond; runs as non-root |
| Quick start commands (`make setup`, `make test`, `make run`) | work as written |
| Secrets in working tree | none |

## Claims corrected or removed

Stop saying these:

1. "Predictions come from the trained RandomForest model." They do not. The score is rule-based.
   The model only produces the confidence value. Say "a rule-based score, with model-derived
   confidence" instead.
2. "1,500 patients across the network" as if it were the training data. The 500/700/300 institution
   counts are hardcoded placeholders. The model trains on 101,763 real patients. Keep the two
   separate.
3. "Full MLOps loop with DVC versioning." DVC is not configured. There is no `.dvc` directory and
   nothing is DVC-tracked. Say the DAGs contain DVC calls that are currently inert.
4. "37 tests." It is now 49. Use the current number.
5. "GDPR / HIPAA compliant." The docs describe intended handling. There is no audit or
   certification. Say "GDPR and HIPAA design notes".
6. "Production-grade Kubernetes manifests" and similar. The k8s and Terraform code is not applied
   or validated. Describe it as intended infrastructure.
7. Any deployment, uptime or hybrid-VPN claim stated as fact. The VPN exists only as unapplied
   Terraform in `hybrid.tf`.
8. "13-module Terraform stack." There are 13 `.tf` files and zero reusable `module` blocks. Say
   "13 Terraform configuration files".
9. The health endpoint implying the database and MLflow are connected. It never checked them; it
   now reports liveness only. The API does not connect to a database at all.

## Found but deliberately not changed

- The prediction endpoint stays rule-based. Wiring in the model would change outputs and break the
  demo presets and their tests. This is a product decision for the author, so it is documented
  rather than changed. See `docs/DESIGN_DECISIONS.md`.
- `sqlalchemy` and `psycopg2-binary` were kept. They are unused by `src` today but are the
  intended database layer and are transitive dependencies of MLflow, so removing them buys little
  and risks the MLflow path.
- The compliance and hybrid-cloud documents under `docs/` were left as intent and flagged in
  `docs/LIMITATIONS.md`, rather than rewritten, since they are aspirational design notes.
- The Dockerfile base image is `python:3.10-slim`, not pinned to a digest. Digest pinning is safer
  but hard to verify offline; the trade-off is noted here.
- The Dockerfile runs four Uvicorn workers while the app keeps state in memory. Fixing this
  correctly means moving state to a store, which is out of scope for a hardening pass. It is
  documented in `docs/LIMITATIONS.md`.
- Untracked personal files in the repo root (`presentation.md`, `de_presentation.md`,
  `2presentation.md`, `Ar_explain.md`, `En_explain.md`, `explain.md`) were left alone. They are
  the author's own notes, are not committed, and deleting them could destroy work. Remove them
  before making the repository public.

## The three weakest remaining aspects, ranked

1. The core claim and the core code still diverge. This is billed as an ML prediction platform, but
   the prediction is a four-line rule and the model reaches only ROC-AUC 0.63. A senior reviewer
   will notice within minutes. Fix: either wire the model into the prediction path and calibrate
   it, or reframe the project honestly as a rules engine with an ML pipeline attached. The README
   and docs now do the reframing; the code should eventually follow.
2. The system is a set of services that mostly do not talk to each other. The API does not use
   PostgreSQL, DVC is not configured, and Airflow, MLflow, Grafana and MinIO are present but not
   exercised by any verified path. It reads as breadth over depth. Fix: pick one real thread, for
   example ingest to train to serve with MLflow and Postgres actually connected, and make it work
   end to end, then trim the rest.
3. Auth and state are demo-grade. Passwords are compared in plain text, users live in memory, the
   JWT secret has a default, and the container runs four workers over per-worker state. Fix: hash
   passwords with the already-present passlib, move users to Postgres, require `JWT_SECRET` at
   startup, and make the worker count consistent with the state model.
