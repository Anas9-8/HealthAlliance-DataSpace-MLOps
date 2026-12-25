import hashlib
import json
import logging
import os
import socket
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Literal

import pandas as pd
import requests as http_requests
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.auth import (
    JWT_ALGO,
    TOKEN_TTL_HOURS,
    VALID_ROLES,
    JWTError,
    authenticate,
    decode_token,
    hash_password,
    make_token,
    seed_users,
)
from src.data import (
    generate_training_data,
    payload_hash,
    preprocess_features,
    validate_fhir_patient,
)
from src.db import (
    FollowUpDecision,
    IngestedRecord,
    Prediction,
    User,
    get_session,
    init_db,
    ping,
    session_scope,
)
from src.followup import STEPS, order_calls, required_steps
from src.models import (
    FEATURES,
    RISK_HIGH_CUTOFF,
    RISK_MEDIUM_CUTOFF,
    RiskModel,
    build_inference_pipeline,
    load_risk_model_from_file,
    load_risk_model_from_registry,
    risk_band,
    save_model,
    train_model,
)
from src.monitoring import (
    ACTIVE_CONNECTIONS,
    REQUEST_COUNT,
    REQUEST_DURATION,
    record_prediction,
    start_metrics_server,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("healthalliance.api")


def _csv_env(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


VALID_API_KEYS = set(_csv_env("API_KEYS", "dev-key-klinik_a,dev-key-klinik_b,dev-key-klinik_c"))
ALLOWED_ORIGINS = _csv_env(
    "ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000,http://localhost:3001"
)
MODEL_PATH = os.getenv("MODEL_OUTPUT_PATH", "models/readmission_model.pkl")
METRICS_PATH = os.getenv("METRICS_OUTPUT_PATH", "metrics/train_metrics.json")
TRAINING_DATA_PATH = os.getenv("TRAINING_DATA_PATH", "data/processed/patients.csv")
SYNTHETIC_FALLBACK_SIZE = 1000

# When set, the API loads the model from the MLflow model registry instead of the local pickle,
# for example MODEL_URI=models:/HealthAllianceReadmissionModel/1. If the registry is unreachable
# the API falls back to MODEL_PATH so it can still start.
MODEL_URI = os.getenv("MODEL_URI")
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI")

_training: dict[str, object] = {
    "running": False,
    "started_at": None,
    "completed_at": None,
    "roc_auc": None,
    "error": None,
    "n_samples": None,
}
_risk_model: RiskModel | None = None
_roc_auc: float | None = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_training_frame(n_synthetic: int = SYNTHETIC_FALLBACK_SIZE) -> tuple[pd.DataFrame, str]:
    """Return a training frame and a label for its source.

    Uses the processed patient CSV when present, otherwise a synthetic fallback so the API can
    still start and train in an environment without the dataset.
    """
    if os.path.exists(TRAINING_DATA_PATH):
        raw = pd.read_csv(TRAINING_DATA_PATH)
        df = preprocess_features(raw)
        df["readmitted"] = raw["readmitted"].values
        return df, f"real:{TRAINING_DATA_PATH}"
    return generate_training_data(n_synthetic, seed=42), "synthetic"


def _train_and_cache() -> RiskModel:
    """Train from the configured data source, write the artefact and return the loaded model."""
    global _roc_auc
    df, source = _build_training_frame()
    logger.info("Training model on %d rows from %s", len(df), source)
    model, scaler, metrics = train_model(df)
    _roc_auc = metrics["roc_auc"]
    save_model(model, scaler, MODEL_PATH)
    logger.info("Model trained. ROC-AUC=%.4f", _roc_auc)
    return load_risk_model_from_file(MODEL_PATH, roc_auc=_roc_auc)


def _load_model() -> RiskModel:
    """Resolve the model to serve, preferring the MLflow registry when one is configured."""
    global _risk_model, _roc_auc
    if _risk_model is not None:
        return _risk_model

    if MODEL_URI:
        try:
            _risk_model = load_risk_model_from_registry(MODEL_URI, MLFLOW_TRACKING_URI)
            logger.info("Loaded model from MLflow registry: %s", MODEL_URI)
            return _risk_model
        except Exception as exc:  # noqa: BLE001 - registry failures must not stop the API
            logger.warning(
                "Could not load %s from MLflow (%s). Falling back to %s.",
                MODEL_URI,
                exc,
                MODEL_PATH,
            )

    if os.path.exists(MODEL_PATH):
        if _roc_auc is None:
            _roc_auc = _recorded_roc_auc()
        _risk_model = load_risk_model_from_file(MODEL_PATH, roc_auc=_roc_auc)
    else:
        _risk_model = _train_and_cache()
    return _risk_model


def _recorded_roc_auc() -> float | None:
    """Read the ROC-AUC of the current artefact from the metrics file the training run wrote."""
    try:
        with open(METRICS_PATH, encoding="utf-8") as f:
            return float(json.load(f)["roc_auc"])
    except (OSError, KeyError, ValueError):
        return None


def _retrain(n_patients: int = SYNTHETIC_FALLBACK_SIZE) -> None:
    global _risk_model, _roc_auc
    _training.update(running=True, started_at=_now_iso(), error=None, completed_at=None)
    try:
        df, _ = _build_training_frame(n_patients)
        model, scaler, metrics = train_model(df)
        save_model(model, scaler, MODEL_PATH)
        _roc_auc = metrics["roc_auc"]
        _risk_model = load_risk_model_from_file(MODEL_PATH, roc_auc=_roc_auc)
        _training.update(roc_auc=metrics["roc_auc"], n_samples=len(df), completed_at=_now_iso())
    except (OSError, ValueError) as exc:
        logger.exception("Retraining failed")
        _training["error"] = str(exc)
    finally:
        _training["running"] = False


def set_risk_model(model: RiskModel | None) -> None:
    """Replace the model the API serves. Used by tests and by the retrain path."""
    global _risk_model
    _risk_model = model


api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
_bearer = HTTPBearer(auto_error=False)


def _api_key_principal(key: str) -> str:
    """Identify an API-key caller in the audit trail without storing the key itself."""
    return "api-key:" + hashlib.sha256(key.encode()).hexdigest()[:8]


def _check_token(token: str) -> dict[str, Any]:
    try:
        return decode_token(token)
    except JWTError:
        raise HTTPException(401, "Invalid or expired token")


async def require_jwt(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    if not creds:
        raise HTTPException(401, "Authorization required")
    return _check_token(creds.credentials)


async def require_admin(user: dict = Depends(require_jwt)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(403, "Admin access required")
    return user


async def require_auth(
    key: str | None = Depends(api_key_header),
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """Accept either a known API key or a valid JWT. Returns the caller's audit identity."""
    if key and key in VALID_API_KEYS:
        return _api_key_principal(key)
    if creds:
        return str(_check_token(creds.credentials).get("sub", "unknown"))
    raise HTTPException(403, "Invalid or missing authentication")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with session_scope() as session:
        created = seed_users(session)
    if created:
        logger.info("Created %d seed user accounts", created)
    _load_model()
    port = int(os.getenv("METRICS_PORT", "8001"))
    threading.Thread(target=lambda: start_metrics_server(port), daemon=True).start()
    yield


app = FastAPI(title="HealthAlliance DataSpace API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "PUT"],
    allow_headers=["*"],
)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    ACTIVE_CONNECTIONS.inc()
    t = time.time()
    resp = await call_next(request)
    REQUEST_COUNT.labels(
        method=request.method, endpoint=request.url.path, status=str(resp.status_code)
    ).inc()
    REQUEST_DURATION.labels(method=request.method, endpoint=request.url.path).observe(
        time.time() - t
    )
    ACTIVE_CONNECTIONS.dec()
    return resp


class PatientRiskRequest(BaseModel):
    patient_id: str
    age: int = Field(ge=0, le=130)
    gender: str
    conditions: list[str]
    medications: list[str]
    recent_encounters: int = Field(ge=0)
    institution_id: str | None = None


class PatientRiskResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    patient_id: str
    readmission_risk: float
    risk_level: str
    confidence: float
    predicted_readmission: bool
    model_version: str
    recommendations: list[str]


class PredictionRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    id: int
    patient_id: str
    institution_id: str | None
    probability: float
    risk_level: str
    predicted_class: int
    model_version: str
    requested_by: str
    created_at: datetime


class DischargePatient(BaseModel):
    """What the ward knows on the day before discharge."""

    patient_id: str = Field(min_length=1, max_length=64)
    age: int = Field(ge=0, le=130)
    gender: str
    num_conditions: int = Field(ge=0, le=50)
    num_medications: int = Field(ge=0, le=100, description="Different medicines during the stay")
    recent_encounters: int = Field(ge=0, le=100, description="Hospital stays in the past year")
    discharge_medications: int = Field(ge=0, le=100, description="Medicines prescribed to go home")
    complex_need: bool = Field(description="Found by staff in the assessment, never by the model")
    home_care: bool = Field(description="A care service came before the hospital stay")


class FollowUpRequest(BaseModel):
    capacity: int = Field(ge=0, le=500, description="Phone calls the team can make")
    patients: list[DischargePatient] = Field(min_length=1, max_length=500)


class DecisionRequest(BaseModel):
    patient_id: str = Field(min_length=1, max_length=64)
    step: str
    decision: Literal["done", "not_needed"]
    reason: str = Field(default="", max_length=300)


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    patient_id: str
    step: str
    decision: str
    reason: str
    decided_by: str
    created_at: datetime


class IngestResponse(BaseModel):
    accepted: int
    rejected: int
    errors: list[str]


class IngestedRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    id: int
    resource_type: str
    resource_id: str
    institution_id: str | None
    gender: str | None
    birth_date: str | None
    payload_hash: str
    object_key: str | None
    source: str
    received_by: str
    received_at: datetime


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    username: str
    role: str


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=72)
    role: str


class RetrainRequest(BaseModel):
    n_patients: int = 1000


class HealthCheck(BaseModel):
    status: str
    version: str
    services: dict


@app.get("/")
async def root():
    return {
        "message": "HealthAlliance DataSpace MLOps Platform",
        "version": "1.0.0",
        "institutions": ["Klinik A", "Klinik B", "Klinik C"],
        "endpoints": {"docs": "/docs", "health": "/health", "predict": "/api/v1/predict"},
    }


@app.get("/health", response_model=HealthCheck)
async def health():
    # Liveness probe for the API process only. Dependency reachability is reported by
    # GET /health/ready and GET /api/v1/services, which actively probe.
    return {"status": "healthy", "version": "1.0.0", "services": {"api": "running"}}


@app.get("/health/ready")
async def ready():
    """Readiness probe. The API is only ready when the database and a model are available."""
    db_ok = ping()
    model_ok = _risk_model is not None
    status_code = 200 if (db_ok and model_ok) else 503
    body = {
        "status": "ready" if status_code == 200 else "not-ready",
        "database": "up" if db_ok else "down",
        "model": "loaded" if model_ok else "missing",
    }
    if status_code != 200:
        raise HTTPException(503, body)
    return body


@app.post("/api/v1/auth/login", response_model=LoginResponse)
async def login(req: LoginRequest, session: Session = Depends(get_session)):
    user = authenticate(session, req.username, req.password)
    if user is None:
        raise HTTPException(401, "Invalid username or password")
    return {
        "token": make_token(user.username, user.role),
        "username": user.username,
        "role": user.role,
    }


@app.get("/api/v1/auth/me")
async def me(user=Depends(require_jwt)):
    return {"username": user["sub"], "role": user["role"]}


@app.post("/api/v1/predict", response_model=PatientRiskResponse)
async def predict(
    request: PatientRiskRequest,
    principal: str = Depends(require_auth),
    session: Session = Depends(get_session),
):
    """Score one patient with the trained model and record the result.

    The returned ``readmission_risk`` is the model's predicted probability of a 30-day
    readmission. ``predicted_readmission`` is the model's hard class decision. The band is
    derived from the probability, not computed separately.
    """
    model = _load_model()
    t = time.time()

    features = {
        "age": request.age,
        "num_conditions": len(request.conditions),
        "num_medications": len(request.medications),
        "recent_encounters": request.recent_encounters,
        "gender_encoded": 1 if request.gender.lower() == "male" else 0,
    }

    probability = model.predict_proba(features)
    predicted_class = model.predict(features)
    level = risk_band(probability)
    # Confidence is the probability the model assigns to the class it chose.
    confidence = max(probability, 1.0 - probability)

    row = Prediction(
        patient_id=request.patient_id,
        institution_id=request.institution_id,
        age=request.age,
        gender=request.gender,
        num_conditions=features["num_conditions"],
        num_medications=features["num_medications"],
        recent_encounters=request.recent_encounters,
        probability=probability,
        predicted_class=predicted_class,
        risk_level=level,
        confidence=confidence,
        model_version=model.version,
        model_source=model.source,
        requested_by=principal,
    )
    try:
        session.add(row)
        session.flush()
    except SQLAlchemyError:
        logger.exception("Could not persist the prediction audit record")
        record_prediction(
            risk_level=level, duration=time.time() - t, confidence=confidence, success=False
        )
        raise HTTPException(503, "Prediction store unavailable, request not recorded")

    record_prediction(risk_level=level, duration=time.time() - t, confidence=confidence)
    return {
        "patient_id": request.patient_id,
        "readmission_risk": round(probability, 4),
        "risk_level": level,
        "confidence": round(confidence, 4),
        "predicted_readmission": bool(predicted_class),
        "model_version": model.version,
        "recommendations": [
            step.text for step in required_steps(len(request.medications), False, False)
        ],
    }


@app.get("/api/v1/predictions", response_model=list[PredictionRecord])
async def list_predictions(
    limit: int = 50,
    user=Depends(require_jwt),
    session: Session = Depends(get_session),
):
    """Most recent rows from the prediction audit trail.

    Ordered by primary key rather than by timestamp. The table is append only, so the key is
    the insertion order, and two rows written in the same clock tick still come back in a
    defined order.
    """
    limit = max(1, min(limit, 500))
    rows = session.scalars(select(Prediction).order_by(desc(Prediction.id)).limit(limit)).all()
    return list(rows)


@app.post("/api/v1/followup")
async def follow_up_list(request: FollowUpRequest, principal: str = Depends(require_auth)):
    """Turn tomorrow's discharges into a to-do list for the staff.

    The required steps come from fixed rules and never depend on the model. The model only
    puts the extra phone calls in order, because the team cannot call everybody.
    """
    if len({p.patient_id for p in request.patients}) != len(request.patients):
        raise HTTPException(422, "Each patient_id may appear only once")
    model = _load_model()
    scores = {
        p.patient_id: model.predict_proba(
            {
                "age": p.age,
                "num_conditions": p.num_conditions,
                "num_medications": p.num_medications,
                "recent_encounters": p.recent_encounters,
                "gender_encoded": 1 if p.gender.lower() == "male" else 0,
            }
        )
        for p in request.patients
    }
    called = order_calls(scores, request.capacity)
    by_id = {p.patient_id: p for p in request.patients}
    return {
        "model_version": model.version,
        "note": "The score only orders the calls. Staff decide every step.",
        "patients": [
            {
                "patient_id": pid,
                "score": round(scores[pid], 4),
                "call": call,
                "steps": [
                    asdict(step)
                    for step in required_steps(
                        by_id[pid].discharge_medications,
                        by_id[pid].complex_need,
                        by_id[pid].home_care,
                    )
                ],
            }
            for pid, call in called
        ],
    }


@app.post("/api/v1/followup/decisions", response_model=DecisionOut, status_code=201)
async def decide(
    request: DecisionRequest,
    principal: str = Depends(require_auth),
    session: Session = Depends(get_session),
):
    """Record what a person decided about one step or the call. Leaving it out needs a reason."""
    if request.step not in (*STEPS, "call"):
        raise HTTPException(422, f"Unknown step. Known steps: {', '.join(STEPS)}, call")
    if request.decision == "not_needed" and not request.reason.strip():
        raise HTTPException(422, "Please give a reason when a step is not needed")
    row = FollowUpDecision(
        patient_id=request.patient_id,
        step=request.step,
        decision=request.decision,
        reason=request.reason.strip(),
        decided_by=principal,
    )
    try:
        session.add(row)
        session.flush()
    except SQLAlchemyError:
        logger.exception("Could not store the decision")
        raise HTTPException(503, "Decision store unavailable, nothing was recorded")
    return row


@app.get("/api/v1/followup/decisions", response_model=list[DecisionOut])
async def list_decisions(
    patient_id: str,
    principal: str = Depends(require_auth),
    session: Session = Depends(get_session),
):
    """All decisions for one patient, oldest first."""
    query = select(FollowUpDecision).where(FollowUpDecision.patient_id == patient_id)
    return list(session.scalars(query.order_by(FollowUpDecision.id)).all())


@app.get("/api/v1/institutions")
async def institutions(
    principal: str = Depends(require_auth), session: Session = Depends(get_session)
):
    """Three invented institutions, with how many predictions each has had served."""
    rows = session.execute(
        select(Prediction.institution_id, func.count(Prediction.id)).group_by(
            Prediction.institution_id
        )
    ).all()
    counts: dict[str | None, int] = {institution: total for institution, total in rows}
    catalogue = [
        ("klinik_a", "Klinik A (example)", "Invented"),
        ("klinik_b", "Klinik B (example)", "Invented"),
        ("klinik_c", "Klinik C (example)", "Invented"),
    ]
    return {
        "institutions": [
            {
                "id": key,
                "name": name,
                "location": location,
                "predictions_served": int(counts.get(key, 0)),
            }
            for key, name, location in catalogue
        ]
    }


@app.post("/api/v1/data/ingest", response_model=IngestResponse)
async def ingest(
    records: list[dict[str, Any]],
    institution_id: str | None = None,
    principal: str = Depends(require_auth),
    session: Session = Depends(get_session),
):
    """Validate Patient resources at the boundary and index the ones that pass.

    Every record goes through ``src.data.validate_fhir_patient``. A rejected record is
    reported with its specific reasons and nothing is written for it. An accepted record gets
    one row in ``ingested_records``, so what has been ingested is queryable rather than only
    logged.
    """
    accepted, rejected = 0, 0
    errors: list[str] = []
    rows: list[IngestedRecord] = []

    for index, record in enumerate(records):
        problems = validate_fhir_patient(record)
        if problems:
            rejected += 1
            identifier = record.get("id") if isinstance(record, dict) else None
            label = identifier if isinstance(identifier, str) and identifier else f"index {index}"
            errors.extend(f"Record {label}: {problem}" for problem in problems)
            continue
        accepted += 1
        rows.append(
            IngestedRecord(
                resource_type=record["resourceType"],
                resource_id=record["id"],
                institution_id=institution_id,
                gender=record.get("gender"),
                birth_date=record.get("birthDate"),
                payload_hash=payload_hash(record),
                object_key=None,
                source="api",
                received_by=principal,
            )
        )

    if rows:
        try:
            session.add_all(rows)
            session.flush()
        except SQLAlchemyError:
            logger.exception("Could not index the accepted records")
            raise HTTPException(503, "Ingestion store unavailable, records not indexed")

    return {"accepted": accepted, "rejected": rejected, "errors": errors}


@app.get("/api/v1/data/ingested", response_model=list[IngestedRecordOut])
async def list_ingested(
    limit: int = 50,
    institution_id: str | None = None,
    user=Depends(require_jwt),
    session: Session = Depends(get_session),
):
    """The most recently indexed FHIR records, newest first, optionally by institution."""
    limit = max(1, min(limit, 500))
    query = select(IngestedRecord)
    if institution_id:
        query = query.where(IngestedRecord.institution_id == institution_id)
    return list(session.scalars(query.order_by(desc(IngestedRecord.id)).limit(limit)).all())


@app.get("/api/v1/admin/users")
async def list_users(admin=Depends(require_admin), session: Session = Depends(get_session)):
    users = session.scalars(select(User).order_by(User.id)).all()
    return {"users": [{"id": u.id, "username": u.username, "role": u.role} for u in users]}


@app.post("/api/v1/admin/users", status_code=201)
async def create_user(
    req: CreateUserRequest, admin=Depends(require_admin), session: Session = Depends(get_session)
):
    if req.role not in VALID_ROLES:
        raise HTTPException(400, f"role must be one of {', '.join(VALID_ROLES)}")
    if session.scalar(select(User).where(User.username == req.username)) is not None:
        raise HTTPException(409, "Username already exists")
    user = User(username=req.username, password_hash=hash_password(req.password), role=req.role)
    session.add(user)
    session.flush()
    return {"status": "created", "id": user.id, "username": user.username, "role": user.role}


@app.delete("/api/v1/admin/users/{user_id}")
async def delete_user(
    user_id: int, admin=Depends(require_admin), session: Session = Depends(get_session)
):
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    if user.username == admin["sub"]:
        raise HTTPException(400, "Cannot delete your own account")
    username = user.username
    session.delete(user)
    return {"status": "deleted", "username": username}


@app.post("/api/v1/admin/retrain")
async def retrain(req: RetrainRequest, admin=Depends(require_admin)):
    if _training["running"]:
        raise HTTPException(409, "Training is already running")
    threading.Thread(target=_retrain, kwargs={"n_patients": req.n_patients}, daemon=True).start()
    return {"status": "started", "n_patients": req.n_patients}


@app.get("/api/v1/admin/retrain/status")
async def retrain_status(user=Depends(require_jwt)):
    return {**_training, "current_roc_auc": _roc_auc}


def _http_ok(url: str, timeout: float = 1.5) -> bool:
    try:
        return http_requests.get(url, timeout=timeout).status_code < 500
    except http_requests.RequestException:
        return False


def _tcp_ok(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@app.get("/api/v1/services")
async def services(user=Depends(require_jwt)):
    checks = [
        {
            "name": "FastAPI",
            "desc": "ML prediction API",
            "url": None,
            "host": "self",
            "port": 8000,
            "ext": 8000,
            "docs": "http://localhost:8000/docs",
        },
        {
            "name": "Metrics",
            "desc": "Prometheus scrape endpoint",
            "url": None,
            "host": "localhost",
            "port": 8001,
            "ext": 8001,
            "docs": None,
        },
        {
            "name": "Frontend",
            "desc": "React dashboard UI",
            "url": "http://frontend:80",
            "host": "frontend",
            "port": 80,
            "ext": 5173,
            "docs": "http://localhost:5173",
        },
        {
            "name": "PostgreSQL",
            "desc": "Users and prediction audit trail",
            "url": None,
            "host": "postgres",
            "port": 5432,
            "ext": 5432,
            "docs": None,
        },
        {
            "name": "MLflow",
            "desc": "Experiment tracking",
            "url": "http://mlflow:5000/",
            "host": "mlflow",
            "port": 5000,
            "ext": 5050,
            "docs": "http://localhost:5050",
        },
        {
            "name": "Prometheus",
            "desc": "Metrics collection",
            "url": "http://prometheus:9090/-/healthy",
            "host": "prometheus",
            "port": 9090,
            "ext": 9091,
            "docs": "http://localhost:9091",
        },
        {
            "name": "Grafana",
            "desc": "Monitoring dashboards",
            "url": "http://grafana:3000/api/health",
            "host": "grafana",
            "port": 3000,
            "ext": 3001,
            "docs": "http://localhost:3001",
        },
        {
            "name": "MinIO",
            "desc": "S3-compatible storage",
            "url": "http://minio:9000/minio/health/live",
            "host": "minio",
            "port": 9000,
            "ext": 9000,
            "docs": "http://localhost:9001",
        },
        {
            "name": "Airflow",
            "desc": "Pipeline scheduler (DAGs)",
            "url": "http://airflow:8080/health",
            "host": "airflow",
            "port": 8080,
            "ext": 8085,
            "docs": "http://localhost:8085",
        },
    ]
    results = []
    for s in checks:
        if s["name"] == "PostgreSQL":
            ok = ping()
        elif s["host"] == "self":
            ok = True
        elif s["url"]:
            ok = _http_ok(s["url"])
        else:
            ok = _tcp_ok(s["host"], s["port"])
        results.append(
            {
                "name": s["name"],
                "description": s["desc"],
                "port": s["ext"],
                "status": "healthy" if ok else "unreachable",
                "docs": s["docs"],
            }
        )
    return {"services": results, "checked_at": _now_iso()}


@app.get("/api/v1/model/info")
async def model_info(user=Depends(require_jwt), session: Session = Depends(get_session)):
    model = _load_model()
    served = session.scalar(select(func.count(Prediction.id))) or 0
    return {
        "model_type": type(getattr(model.estimator, "_final_estimator", model.estimator)).__name__,
        "n_estimators": 100,
        "features": list(FEATURES),
        "roc_auc": _roc_auc,
        "model_version": model.version,
        "model_source": model.source,
        "risk_bands": {"medium_cutoff": RISK_MEDIUM_CUTOFF, "high_cutoff": RISK_HIGH_CUTOFF},
        "jwt_ttl_hours": TOKEN_TTL_HOURS,
        "jwt_algorithm": JWT_ALGO,
        "model_path": MODEL_PATH,
        "model_exists": os.path.exists(MODEL_PATH),
        "predictions_recorded": int(served),
        "training_status": _training,
    }


__all__ = ["app", "build_inference_pipeline", "set_risk_model"]


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
