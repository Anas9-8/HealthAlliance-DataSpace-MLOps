# Gap Closure Report 2

Branch: `feature/close-remaining-gaps`, off `main`. The counts here are the state at the time of this pass. The current numbers are in docs/VERIFIED_FACTS.md; the suite has grown to 214 tests since.

Every result below was produced by running
the command named, on this machine, on 2026-08-18. Nothing here is inferred.

Before this pass: 171 tests, 89 percent coverage, a four-field FHIR check, Kubernetes manifests
validated only against schemas, Terraform never validated, and ingested payloads landing only
in MinIO.

After: 184 tests, 89 percent coverage, structural FHIR R4B validation, manifests applied to a
real ephemeral cluster, Terraform formatted, valid and lint clean in CI, and every accepted
record indexed in PostgreSQL.

## Gap 1. FHIR validation

**What changed.** Option A. `src/data/__init__.py` now validates against the `fhir.resources`
R4B `Patient` model, which is generated from the published StructureDefinitions. That enforces
element names, element types, cardinality, the primitive patterns for `id` and `date`, and
rejects any element the resource does not define, including nested ones. Two rules the
generated model does not enforce are added on top: the required AdministrativeGender binding,
and the 64 character bound on the FHIR id type.

A third layer is the HealthAlliance ingestion profile. R4B `Patient` has no required elements
at all, so `{"resourceType": "Patient"}` is a conformant Patient and useless to this project.
`id`, `gender` and `birthDate` are required here, and those errors are prefixed `profile:` so
nobody mistakes a local rule for a FHIR rule.

The API and the ingestion DAG both call the same validator. The generated model is imported on
first use, because building it costs about 20 seconds and that was long enough to break pod
startup in Kubernetes.

**Proof.**

```
pytest tests/test_data.py            # 50 tests
pytest tests/test_api.py -k ingest
```

Rejections covered: an element the resource does not define, a nested element of the wrong type
reported as `name.0.family`, a gender of the wrong type, a gender outside the value set, five
malformed date forms, an over-long id, and a structurally valid Patient that the profile still
refuses.

**Still not true.** No terminology server is consulted for any other binding. No profile beyond
the base definition is applied. Bundles and references are not resolved. FHIRPath invariants are
not evaluated. Only `Patient` is accepted.

**CV sentence:**

> Eingehende Patientendaten werden gegen die generierte FHIR-R4B-Patient-StructureDefinition
> geprüft, ergänzt um das verbindliche AdministrativeGender-Value-Set und ein dokumentiertes
> Aufnahmeprofil; ungültige Datensätze werden an der Systemgrenze mit konkreter Begründung
> abgewiesen.

## Gap 2. Kubernetes

**What changed.** `scripts/kind_smoke.sh` creates a kind cluster, builds and side loads the
images, installs the ServiceMonitor CRD, applies every manifest through a real API server,
waits for the database and API Deployments to reach a ready state, asserts the HPA,
ServiceAccounts, Role, RoleBinding, ServiceMonitor and Ingress exist, calls the API's readiness
endpoint from inside the cluster, and deletes the cluster. The `kind-cluster` job in CI runs it
on every push.

Applying the manifests for real found four defects that kubeconform cannot see. All four are
fixed:

1. `monitoring-deployment.yaml` used a `monitoring` namespace that no manifest created. Four
   objects were rejected outright. The Namespace is now declared.
2. The Ingress placeholder hosts, `api.REPLACE_WITH_DOMAIN`, are not valid RFC 1123 names, so
   the API server rejected the Ingress. The CI deploy job hid that behind `2>/dev/null || true`.
   The hosts now use the RFC 2606 documentation domain and the `|| true` is gone.
3. The frontend image hardcoded the compose hostname as its nginx upstream, so the container
   crash looped anywhere else. The upstream is now an environment variable, defaulted for
   compose and set to the Kubernetes Service in the deployment.
4. The API pod never became ready. The image runs 4 Uvicorn workers, each measuring 174 MiB
   resident, against a 512Mi limit. The cgroup OOM killer took the workers down during startup,
   which the kernel log confirms. Resources are now sized from that measurement and a startup
   probe stops the liveness probe racing a slow first start.

**Proof.**

```
scripts/kind_smoke.sh
```

Last run ended with `deployment "healthalliance-api" successfully rolled out`, the object
assertions passing, and the in-cluster call returning
`{"status":"ready","database":"up","model":"loaded"}`, which means the API pod reached the
PostgreSQL pod through its Service. Then `kind smoke test passed`.

**Still not true.** One node, so this exercises scheduling and readiness, not scaling. No
metrics-server is installed, so the HPA is accepted but never scales anything. Nothing is
deployed to a persistent or cloud cluster. There is no live URL and no uptime.

**CV sentence:**

> Kubernetes-Manifeste inklusive HorizontalPodAutoscaler und RBAC, in der CI gegen die
> Schemata validiert und zusätzlich auf einem kurzlebigen kind-Cluster real angewendet, bis
> Datenbank und API den Ready-Zustand erreichen; ein dauerhafter oder Cloud-Cluster wurde nicht
> betrieben.

## Gap 3. Terraform

**What changed.** `scripts/validate_terraform.sh` runs `terraform fmt -check -recursive`,
`terraform init -backend=false`, `terraform validate` and `tflint`. The `terraform` job in CI
runs it. Getting to clean fixed three real problems:

1. The `archive` provider was missing from `required_providers` although `lambda.tf` uses
   `data "archive_file"`.
2. `demo_mode` was declared but never used. It is now wired to the RDS `multi_az` decision that
   a comment described as "dev environment; set true for production".
3. `on_premise_cidr` was declared but never used, and the `hybrid.tf` header told you to set it.
   The VPN uses BGP, so routes are learned dynamically and the variable was dead. It is removed
   and the comment corrected.

`terraform fmt` reformatted 7 files.

**Proof.**

```
make tf-validate
```

Output ends with `Terraform configuration is formatted, valid and lint clean.`

**Still not true.** No plan has been run against real infrastructure. Running `terraform plan`
with empty credentials fails with `No valid credential sources found`, because the AWS provider
authenticates before it can refresh. That is stated rather than worked around. Validation
catches syntax, references, types and provider schemas. It does not catch a bad AMI filter or an
IAM policy that will not attach.

**CV sentence:**

> Infrastruktur als Code mit Terraform: 13 Konfigurationsdateien für VPC, EKS, RDS, ECR, S3 und
> VPN, in der CI mit fmt, validate und tflint geprüft; angewendet wurde die Infrastruktur nicht,
> und ein Plan gegen eine reale AWS-Umgebung liegt nicht vor.

## Gap 4. PostgreSQL and where ingested data goes

**What changed.** The substance, not just the wording. Every accepted Patient resource now
creates one row in a new `ingested_records` table, from the API and from the Airflow DAG. The
row carries the resource type and id, the institution, gender, birth date, a stable payload
hash, the source, the caller, a timestamp and, for DAG runs, the object key of the MinIO object
holding the payload. A rejected record creates nothing. `GET /api/v1/data/ingested` returns the
index, filterable by institution.

The two stores now have distinct, statable jobs. MinIO holds the FHIR payloads. PostgreSQL holds
the queryable index over them, plus the user accounts and the prediction audit trail.

**Proof.**

```
pytest tests/test_db.py    # 12 tests
docker compose exec airflow airflow dags test fhir_data_ingestion 2026-08-19
docker compose exec postgres psql -U healthalliance -d healthalliance_db \
  -c "SELECT institution_id, count(*) FROM ingested_records GROUP BY institution_id;"
```

That DAG run indexed 15 accepted records, 5 per institution, each with its object key. The 3
records the validator rejected produced no rows.

**Still not true.** The index records that a resource arrived and where it is. It does not store
the payload, and nothing reads the index back into the model pipeline. Repeated ingestion of the
same resource appends another row: this is a log of ingestion events, not a deduplicated patient
master index.

**CV sentence:**

> Datenaufnahme und Qualität: validierte FHIR-Ressourcen werden als Objekte in einem
> S3-kompatiblen Speicher (MinIO) abgelegt, jeder angenommene Datensatz wird zusätzlich
> strukturiert in PostgreSQL indexiert und ist dort abfragbar; PostgreSQL hält außerdem die
> Benutzerkonten und den Audit-Trail der Vorhersagen.

## One more correction you should make

The cover letter says HealthAlliance is secured by **37 automatisierten Tests**. That number is
from before the audit. The suite now has 184 tests, of which 180 run in the project virtualenv
and 4 run in the Airflow image. Understating is safer than overstating, but it does not match,
and the repository is public.

> Meine Datenplattform HealthAlliance ist mit 184 automatisierten Tests abgesichert, bei einer
> Zeilenabdeckung von 89 Prozent.

## Verification record

Every check below was executed.

| Check | Command | Result |
|---|---|---|
| Test suite, SQLite | `pytest tests/ -q` | 180 passed, 1 skipped |
| Coverage of `src` | `pytest tests/ --cov=src` | 89 percent |
| Black, Flake8, Mypy | `make lint` | clean |
| actionlint | `make ci-lint` | no findings |
| Kubernetes schemas | `make k8s-validate` | 24 resources, 13 files, 0 errors |
| Kubernetes on a real cluster | `scripts/kind_smoke.sh` | passed, API reached ready |
| Terraform | `make tf-validate` | fmt, validate and tflint all clean |
| Airflow DAG parse | `scripts/check_dags.py` | both DAGs OK, 5 and 3 tasks |
| Airflow ingestion run | `airflow dags test fhir_data_ingestion` | success, 15 records indexed |
| Compose API and frontend | `docker compose up -d` then curl | ready, frontend proxies to the API |
