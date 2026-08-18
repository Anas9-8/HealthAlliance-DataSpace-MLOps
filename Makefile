.PHONY: setup env test test-postgres lint format run up down data train dvc-repro k8s-validate \
	kind-smoke tf-validate ci-lint clean

# Create a virtual environment and install dependencies.
setup: env
	python -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

# Create .env from .env.example with a generated JWT secret, if it does not exist yet.
# The API refuses to start without JWT_SECRET, and docker compose reads this file.
env:
	@test -f .env || { \
		sed "s|^JWT_SECRET=.*|JWT_SECRET=$$(openssl rand -hex 32)|" .env.example > .env; \
		echo "Wrote .env with a generated JWT_SECRET"; \
	}

# Run the test suite with coverage against the default SQLite database.
test:
	.venv/bin/pytest tests/ -v --cov=src --cov-report=term-missing

# Run the same suite against a real PostgreSQL started with docker compose.
test-postgres:
	docker compose up -d postgres
	DATABASE_URL=postgresql://healthalliance:healthalliance_password_change_in_production@localhost:5432/healthalliance_db \
		.venv/bin/pytest tests/ -q

# Check formatting, style and types.
lint:
	.venv/bin/black --check src/ tests/ scripts/ airflow/
	.venv/bin/flake8 src/ tests/ scripts/ airflow/
	.venv/bin/mypy src/ --ignore-missing-imports

# Apply formatting in place.
format:
	.venv/bin/black src/ tests/ scripts/ airflow/

# Run the API locally. It trains on data/processed/patients.csv at startup if no model exists.
run: env
	set -a; . ./.env; set +a; \
		.venv/bin/uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload

# Start or stop the full local stack.
up: env
	docker compose up -d --build

down:
	docker compose down

# Rebuild the processed dataset from the UCI source.
data:
	.venv/bin/python scripts/prepare_data.py

# Train and log the run to MLflow. Override MLFLOW_TRACKING_URI to use the compose server.
train:
	.venv/bin/python scripts/train.py --data data/processed/patients.csv

# Reproduce the whole data and training pipeline through DVC. The venv goes on PATH so the
# `python` inside each stage command is the project interpreter.
dvc-repro:
	PATH="$(CURDIR)/.venv/bin:$$PATH" .venv/bin/dvc repro

# Validate every Kubernetes manifest against the upstream schemas.
k8s-validate:
	scripts/validate_k8s.sh

# Apply every manifest to an ephemeral kind cluster and wait for the workloads to be ready.
# A higher bar than k8s-validate: a real API server accepts the objects and real controllers
# act on them. Needs docker, kind and kubectl. Creates the cluster and deletes it again.
kind-smoke:
	scripts/kind_smoke.sh

# Format-check, validate and lint the Terraform. Never talks to AWS.
tf-validate:
	scripts/validate_terraform.sh

# Lint the GitHub Actions workflows, including shellcheck over every run block.
ci-lint:
	docker run --rm -v "$(CURDIR):/repo" --workdir /repo rhysd/actionlint:latest -color

clean:
	rm -rf .venv .pytest_cache .mypy_cache
	find . -type d -name __pycache__ -not -path './frontend/*' -exec rm -rf {} +
