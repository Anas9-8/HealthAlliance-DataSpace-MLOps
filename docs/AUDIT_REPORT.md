# Engineering Audit Report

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

The remaining sections are filled in as later phases complete.

## Phase 2 - Truth audit

See `docs/VERIFIED_FACTS.md` for the claims that hold. Corrections are listed at the end of this
report under "Claims corrected or removed".

## Phase 3 - Removals

(filled in below as work proceeds)

## Phase 4 - Code quality

(filled in below as work proceeds)

## Phase 5 - Tests

(filled in below as work proceeds)

## Phase 6 - Security

(filled in below as work proceeds)

## Phase 7 - Reproducibility

(filled in below as work proceeds)

## Phase 8 - Engineering rationale

See `docs/DESIGN_DECISIONS.md` and `docs/LIMITATIONS.md`.

## Phase 9 - README

(filled in below as work proceeds)

## Phase 10 - Final verification

(filled in below as work proceeds)
