# Design Decisions

Each entry records a real choice in the code, the alternative, the reason, and the cost.

## 1. The prediction endpoint is rule-based, with model-backed confidence

Decision: `POST /api/v1/predict` returns a deterministic weighted-threshold score. The trained
RandomForest is used only to compute the `confidence` value.

Alternative: return the model's predicted probability directly.

Reason: on the real data the model reaches ROC-AUC 0.63, which is weak. A transparent rule
produces explainable, stable outputs for a demo and does not change when the model is retrained.
The rule weights follow the model's measured feature-importance order, so the two are aligned.

Trade-off: the endpoint is not true ML inference. This is stated plainly in the README and in
`docs/LIMITATIONS.md`.

## 2. Train on the real UCI dataset, keep a synthetic fallback

Decision: the API and scripts train on 101,763 real diabetic patients. A synthetic generator
remains as a fallback when the CSV is absent.

Alternative: ship only synthetic data, which would let any target metric be claimed.

Reason: real data produces an honest, modest metric and exercises a real preprocessing step
(age-range to midpoint, gender encoding, target mapping).

Trade-off: a 1.8 MB CSV is committed so the project runs offline, and the headline metric is
unimpressive by design.

## 3. Train at startup and cache the model to disk

Decision: `_load_model` loads the pickle if present, otherwise trains from the CSV once and
saves it.

Alternative: require a pre-built artifact or a model registry before the API can start.

Reason: a clean checkout runs with no external services and no manual training step.

Trade-off: first startup spends several seconds training. The pickle is environment-specific,
so it is gitignored rather than committed.

## 4. Accept either an API key or a JWT

Decision: `require_auth` accepts an `X-API-Key` header or a `Bearer` JWT.

Alternative: pick one scheme.

Reason: API keys fit server-to-server calls from institutions; JWT fits the browser UI, which
also needs roles for admin actions.

Trade-off: two auth paths to reason about, and the user store is in memory.

## 5. Keep application state in memory

Decision: users, training status and the loaded model are module-level globals.

Alternative: a database-backed user store and a shared cache.

Reason: it keeps the demo self-contained and easy to read.

Trade-off: state resets on restart and is not shared across workers. This matters because the
Dockerfile runs four Uvicorn workers, so each worker holds its own users and model. See
`docs/LIMITATIONS.md`.

## 6. Expose Prometheus metrics on a separate in-process port

Decision: a `prometheus_client` HTTP server starts in a daemon thread on port 8001, and an HTTP
middleware records request counts and latency.

Alternative: add a `/metrics` route to the main FastAPI app.

Reason: it matches the standard client library and keeps scrape traffic off the API port.

Trade-off: a second port to expose and map. Request metrics are labelled by raw path, which can
create many time series for id-bearing routes.

## 7. Compose for local, Kubernetes and Terraform for the target

Decision: `docker-compose.yml` runs the whole stack locally. `k8s/` and `infra/terraform/`
describe the intended AWS deployment.

Alternative: only provide local compose, or only provide cloud manifests.

Reason: reviewers can run everything locally, while the infra code shows the intended shape.

Trade-off: the cloud path is not exercised by CI and is unverified in this repository.

## 8. Persist the scaler with the model

Decision: `save_model` pickles the fitted `StandardScaler` together with the classifier, and
inference transforms input with that same scaler.

Alternative: refit scaling at inference or skip scaling.

Reason: inference must use the exact statistics seen during training.

Trade-off: pickled scikit-learn objects are sensitive to the library version used to write them.
