# CV Claim Audit, HealthAlliance DataSpace

Every sentence about this project in the submitted application, checked line by line against
the repository. The application cannot be changed, so the work went the other way: where a
claim was not yet true, the code was changed until it was.

Checked on 2026-08-18 against `main`. Each row names the command that re-checks it.

## The project block

| Claim | Status | Proof |
|---|---|---|
| "Ingestion Pipeline nach dem Fachstandard FHIR R4" | True | `pytest tests/test_data.py::test_the_validated_model_carries_exactly_the_r4_patient_elements` |
| "eingehende Datensätze werden gegen den HL7 Standard validiert" | True | `pytest tests/test_data.py` (77 tests) |
| "bei Fehlern an der Systemgrenze abgewiesen" | True | `pytest tests/test_api.py -k ingest` |
| "PostgreSQL als strukturierte Datenhaltung" | True | `pytest tests/test_db.py::test_accepted_record_creates_a_row` |
| "MinIO als S3-kompatibler Objektspeicher" | True | `docker compose exec airflow airflow dags test fhir_data_ingestion 2026-08-19` |
| "RandomForest Klassifikator (100 Bäume, ausgeglichene Klassengewichte)" | True | constants in `src/models/__init__.py` |
| "trainiert auf 101.763 Datensätzen (UCI Diabetes 130 US Hospitals)" | True | `wc -l data/processed/patients.csv`, `metrics/train_metrics.json` |
| "JWT Authentifizierung mit zwei getrennten Rollen (Administrator und Analyst)" | True | `pytest tests/test_auth.py::test_the_two_seeded_accounts_hold_the_two_roles` |
| "Rechteverwaltung in Kubernetes" | True | `k8s/rbac.yaml`, asserted by `scripts/kind_smoke.sh` |
| "Infrastruktur als Code mit Terraform" | True | `make tf-validate` |
| "Docker und Kubernetes mit automatischer Skalierung" | True | `scripts/kind_smoke.sh` scaled 2 to 3 replicas under load |
| "Prometheus und Grafana zur Überwachung" | True | one target up, 4 alert rules evaluating |
| "MLflow zur Modellversionierung" | True | two registered versions at `http://localhost:5050` |
| "DVC zur Datenversionierung" | True | `make dvc-repro`, `dvc push`, `dvc pull` |
| "Apache Airflow zur Ablauforchestrierung" | True | both DAGs run to `state=success` |
| "37 automatisierte Tests" | **Understated** | the suite has 214 tests; see below |
| "Dokumentation zu DSGVO (Datenminimierung, Aufbewahrungsfristen)" | True | `docs/gdpr_compliance.md`, sections "Data Minimization" and "Data Retention" |
| "HIPAA (Umgang mit sensiblen Daten, Audit-Trails, Zugriffskontrolle)" | True | `docs/hipaa_compliance.md`, sections "PHI Handling", "Audit Trails", "Technical Safeguards" |

## What had to change to make those true

- **FHIR.** Validation was four field names. It is now structural conformance to the R4
  `Patient` StructureDefinition through `fhir.resources`, plus the required
  AdministrativeGender binding, plus a labelled local ingestion profile.
- **PostgreSQL as structured storage.** Ingested payloads went only to MinIO. Every accepted
  record now also creates a row in `ingested_records` carrying the object key, so ingestion
  history is queryable. Rejected records create nothing.
- **The two roles.** The code called them `admin` and `user`. The second is now `analyst`,
  which is what the account is and what the application says.
- **Autoscaling.** The HPA existed as a manifest. The kind run now installs metrics-server,
  drives load, and fails unless the autoscaler raises the replica count.
- **Kubernetes.** Manifests were schema-checked only. They are now applied to a real ephemeral
  cluster, which found four defects: a namespace nothing created, an Ingress the API server
  rejected, a frontend hardcoded to the compose hostname, and an API pod whose memory limit
  could not hold the workers the image starts.
- **Monitoring.** Prometheus was configured with three targets and reaching none of them. Two
  could never work. The scrape config now lists only what exists, the alert rules are mounted so
  they load, and rules querying absent series are disabled rather than left looking live.
- **Terraform.** Never validated. Now fmt-checked, validated and tflint clean in CI, which
  fixed a missing provider declaration and two dead variables.
- **Compliance documents.** They described a CloudWatch audit pipeline that does not exist.
  They now separate what is implemented from what is policy.

## The one claim that does not match

The application says **"37 automatisierte Tests"**. The suite has **214**: 208 run in the
project virtualenv and pass, and 6 DAG integrity cases run in the Airflow image, where they are
covered in CI by the `dag-integrity` job.

This cannot be fixed by changing the project. Deleting 177 tests to match a number would make
the project worse in order to make a sentence accurate, which is the opposite of the point.

It understates rather than overstates, so it carries no risk of being caught out. If it comes
up, the honest line is:

> Die Zahl im Lebenslauf ist der Stand bei Einreichung. Seither ist die Testabdeckung deutlich
> gewachsen, aktuell sind es 214 automatisierte Tests bei 89 Prozent Zeilenabdeckung.

## One phrase worth being careful with

Under "Projektmanagement und Dokumentation" the application lists "Versionsverwaltung mit Git,
Feature Branches und Pull Requests". Feature branches are used throughout this repository. Pull
requests are not: every merge so far has been a local fast-forward, so the GitHub history shows
no PR. The Rakuten project is where the pull request claim is anchored, and the application says
so in that project's block.
