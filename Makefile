.PHONY: setup test lint format run up down data clean

# Create a virtual environment and install dependencies.
setup:
	python -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

# Run the test suite with coverage.
test:
	.venv/bin/pytest tests/ -v --cov=src --cov-report=term-missing

# Check formatting, style and types.
lint:
	.venv/bin/black --check src/ tests/ scripts/ airflow/
	.venv/bin/flake8 src/ tests/ scripts/ airflow/
	.venv/bin/mypy src/ --ignore-missing-imports

# Apply formatting in place.
format:
	.venv/bin/black src/ tests/ scripts/ airflow/

# Run the API locally. It trains on data/processed/patients.csv at startup if no model exists.
run:
	.venv/bin/uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload

# Start or stop the full local stack.
up:
	docker compose up -d --build

down:
	docker compose down

# Rebuild the processed dataset from the UCI source (needs the ucimlrepo package).
data:
	.venv/bin/python scripts/prepare_data.py

clean:
	rm -rf .venv .pytest_cache .mypy_cache
	find . -type d -name __pycache__ -not -path './frontend/*' -exec rm -rf {} +
