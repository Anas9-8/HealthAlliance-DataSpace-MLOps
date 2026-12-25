# What GitHub checks on every push

| File | Job | What it does |
|---|---|---|
| `ci-cd.yaml` | test | runs the Python tests with PostgreSQL |
| | manifests | checks every Kubernetes file |
| | kind-cluster | starts a small test cluster, applies the files, asks the service, deletes the cluster |
| | dag-integrity | builds the Airflow image and reads the jobs |
| `code-quality.yaml` | | formatting, common mistakes and types |

Nothing is deployed anywhere and no secrets are needed.
