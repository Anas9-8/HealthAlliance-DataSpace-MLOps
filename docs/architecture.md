# Architecture

```
public dataset ──► DVC: prepare ──► train ──► MLflow (model versions)
                                                 │
invented patients ──► FastAPI service ◄──────────┘
                        │  required steps: src/followup.py, rules with paragraph
                        │  order of calls: RandomForest, 100 trees
                        ▼
        PostgreSQL: predictions, decisions, users, index of records
                        │
          React website (staff)        Prometheus ──► Grafana (operation)

Airflow: starts the import of invented FHIR records and a new training
MinIO:   keeps the imported records as files
```

| Part | Where | Task |
|---|---|---|
| Rules and order | `src/followup.py` | required steps, order of calls. No database, no network |
| Model | `src/models/` | training and prediction with five details per patient |
| Service | `src/api/main.py` | addresses, login, metrics |
| Database | `src/db/` | tables for predictions, decisions, users, records |
| Record check | `src/data/` | checks Patient records in FHIR R4B format |
| Training run | `src/pipelines/` | trains and registers the model in MLflow |
| Website | `frontend/` | React and TypeScript |
| Jobs | `airflow/dags/` | daily import, weekly training |
| Operation | `k8s/`, `docker-compose.yml`, `monitoring/` | start and watch all parts |

Everything runs on one computer with `make up`. The Kubernetes files are only applied to a short-lived test cluster in GitHub Actions. There is no cloud account behind this project.
